//! Native Rust audio inspection (lofty + symphonia) and preview playback (symphonia + cpal).

use anyhow::{anyhow, Result};
use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
use lofty::file::AudioFile;
use lofty::probe::Probe;
use parking_lot::Mutex;
use std::collections::VecDeque;
use std::fs::File;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use symphonia::core::audio::SampleBuffer;
use symphonia::core::codecs::DecoderOptions;
use symphonia::core::errors::Error as SymphoniaError;
use symphonia::core::formats::FormatOptions;
use symphonia::core::io::MediaSourceStream;
use symphonia::core::meta::MetadataOptions;
use symphonia::core::probe::Hint;

#[derive(Debug, Clone, Default)]
pub struct AudioTechnicalInfo {
    pub codec: String,
    pub sample_rate: Option<u32>,
    pub bit_depth: Option<u8>,
    pub channels: Option<u8>,
    pub bitrate_kbps: Option<u32>,
    pub duration_secs: f64,
}

impl AudioTechnicalInfo {
    pub fn quality_badge(&self) -> String {
        let mut parts = Vec::new();
        if !self.codec.is_empty() {
            parts.push(self.codec.clone());
        }
        if let Some(bits) = self.bit_depth {
            parts.push(format!("{bits}-bit"));
        }
        if let Some(rate) = self.sample_rate {
            if rate >= 1000 {
                parts.push(format!("{:.1} kHz", rate as f64 / 1000.0));
            } else {
                parts.push(format!("{rate} Hz"));
            }
        }
        parts.join(" · ")
    }
}

pub fn inspect_audio_file(path: &Path) -> Result<AudioTechnicalInfo> {
    let tagged = Probe::open(path)?.read()?;
    let props = tagged.properties();
    let codec = path
        .extension()
        .and_then(|e| e.to_str())
        .map(|s| s.to_uppercase())
        .unwrap_or_else(|| "AUDIO".into());

    Ok(AudioTechnicalInfo {
        codec,
        sample_rate: props.sample_rate(),
        bit_depth: props.bit_depth(),
        channels: props.channels(),
        bitrate_kbps: props.audio_bitrate(),
        duration_secs: props.duration().as_secs_f64(),
    })
}

pub struct NativeAudioPlayer {
    stop_flag: Mutex<Arc<AtomicBool>>,
    playing_flag: Mutex<Arc<AtomicBool>>,
    current_id: Arc<Mutex<String>>,
    info: Arc<Mutex<Option<AudioTechnicalInfo>>>,
}

impl Default for NativeAudioPlayer {
    fn default() -> Self {
        Self::new()
    }
}

impl NativeAudioPlayer {
    pub fn new() -> Self {
        Self {
            stop_flag: Mutex::new(Arc::new(AtomicBool::new(false))),
            playing_flag: Mutex::new(Arc::new(AtomicBool::new(false))),
            current_id: Arc::new(Mutex::new(String::new())),
            info: Arc::new(Mutex::new(None)),
        }
    }

    pub fn is_playing(&self) -> bool {
        self.playing_flag.lock().load(Ordering::Relaxed)
    }

    pub fn current_track_id(&self) -> String {
        self.current_id.lock().clone()
    }

    pub fn current_info(&self) -> Option<AudioTechnicalInfo> {
        self.info.lock().clone()
    }

    pub fn stop(&self) {
        self.stop_flag.lock().store(true, Ordering::SeqCst);
        self.playing_flag.lock().store(false, Ordering::SeqCst);
        *self.current_id.lock() = String::new();
    }

    pub fn play_file(&self, track_id: String, path: &Path) -> Result<AudioTechnicalInfo> {
        self.stop();
        let tech = inspect_audio_file(path).unwrap_or_default();
        *self.info.lock() = Some(tech.clone());

        let file = File::open(path)?;
        let mss = MediaSourceStream::new(Box::new(file), Default::default());
        let mut hint = Hint::new();
        if let Some(ext) = path.extension().and_then(|e| e.to_str()) {
            hint.with_extension(ext);
        }

        let probed = symphonia::default::get_probe().format(
            &hint,
            mss,
            &FormatOptions::default(),
            &MetadataOptions::default(),
        )?;
        let mut format = probed.format;
        let track = format
            .default_track()
            .ok_or_else(|| anyhow!("No audio track found"))?;
        let track_id_num = track.id;
        let codec_params = track.codec_params.clone();
        let sample_rate = codec_params.sample_rate.unwrap_or(44100);
        let channels = codec_params.channels.map(|c| c.count()).unwrap_or(2).max(1);

        let mut decoder =
            symphonia::default::get_codecs().make(&codec_params, &DecoderOptions::default())?;

        let host = cpal::default_host();
        let device = host
            .default_output_device()
            .ok_or_else(|| anyhow!("No audio output device available"))?;

        let config = cpal::StreamConfig {
            channels: channels as u16,
            sample_rate: cpal::SampleRate(sample_rate),
            buffer_size: cpal::BufferSize::Default,
        };

        let stop_flag = Arc::new(AtomicBool::new(false));
        let playing_flag = Arc::new(AtomicBool::new(true));
        *self.stop_flag.lock() = stop_flag.clone();
        *self.playing_flag.lock() = playing_flag.clone();
        *self.current_id.lock() = track_id;

        let ring = Arc::new(Mutex::new(VecDeque::<f32>::with_capacity(sample_rate as usize * channels * 2)));
        let ring_prod = ring.clone();
        let ring_cons = ring.clone();
        let decode_done = Arc::new(AtomicBool::new(false));
        let decode_done_cons = decode_done.clone();
        let stop_prod = stop_flag.clone();

        std::thread::spawn(move || {
            let mut sample_buf: Option<SampleBuffer<f32>> = None;
            loop {
                if stop_prod.load(Ordering::Relaxed) {
                    break;
                }
                while ring_prod.lock().len() > sample_rate as usize * channels {
                    if stop_prod.load(Ordering::Relaxed) {
                        break;
                    }
                    std::thread::sleep(std::time::Duration::from_millis(15));
                }
                let packet = match format.next_packet() {
                    Ok(p) => p,
                    Err(SymphoniaError::IoError(_)) | Err(SymphoniaError::ResetRequired) => break,
                    Err(_) => break,
                };
                if packet.track_id() != track_id_num {
                    continue;
                }
                if let Ok(decoded) = decoder.decode(&packet) {
                    let spec = *decoded.spec();
                    let buf = sample_buf.get_or_insert_with(|| {
                        SampleBuffer::<f32>::new(decoded.capacity() as u64, spec)
                    });
                    buf.copy_interleaved_ref(decoded);
                    ring_prod.lock().extend(buf.samples().iter().copied());
                }
            }
            decode_done.store(true, Ordering::SeqCst);
        });

        let stop_cons = stop_flag;
        let playing_stream = playing_flag.clone();
        let playing_wait = playing_flag;
        std::thread::spawn(move || {
            let stream_res = device.build_output_stream(
                &config,
                move |data: &mut [f32], _| {
                    let mut q = ring_cons.lock();
                    for sample in data.iter_mut() {
                        *sample = q.pop_front().unwrap_or(0.0);
                    }
                    if q.is_empty() && decode_done_cons.load(Ordering::Relaxed) {
                        playing_stream.store(false, Ordering::Relaxed);
                    }
                },
                |err| tracing::warn!("Audio output stream error: {err}"),
                None,
            );
            if let Ok(stream) = stream_res {
                let _ = stream.play();
                while !stop_cons.load(Ordering::Relaxed) && playing_wait.load(Ordering::Relaxed) {
                    std::thread::sleep(std::time::Duration::from_millis(50));
                }
            }
            playing_wait.store(false, Ordering::Relaxed);
        });

        Ok(tech)
    }
}
