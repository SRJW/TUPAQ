//! Process supervisor, HTTP client, and SSE event stream for TUPAQ's USB/AFC engine.

use anyhow::{anyhow, Context, Result};
use futures_util::StreamExt;
use serde::Deserialize;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::time::Duration;
use tokio::io::{AsyncBufReadExt, BufReader};
use tokio::process::{Child, Command};
use tokio::sync::mpsc;
use tupaq_core::{AppStateSnapshot, LogEntry, ProgressInfo, SettingsState, ToastMessage};

#[derive(Debug, Clone)]
pub struct BridgeConfig {
    pub base_url: String,
    pub token: String,
    pub version: String,
}

#[derive(Debug, Clone)]
pub enum BridgeEvent {
    State(Box<AppStateSnapshot>),
    Log(LogEntry),
    TransferProgress(ProgressInfo),
    AppProgress(ProgressInfo),
    Toast(ToastMessage),
    ArtworkUpdated,
    Settings(SettingsState),
    Disconnected(String),
}

#[derive(Debug, Deserialize)]
struct BridgeReadyLine {
    port: u16,
    token: String,
    #[serde(default)]
    version: String,
}

pub struct EngineProcess {
    child: Child,
    pub config: BridgeConfig,
}

impl EngineProcess {
    pub async fn spawn(synthetic: bool, no_poll: bool, repo_root: Option<&Path>) -> Result<Self> {
        let token = format!(
            "{:016x}{:016x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos(),
            std::process::id()
        );

        let (program, base_args, cwd) = resolve_engine_command(repo_root);
        let mut cmd = Command::new(&program);
        cmd.args(&base_args)
            .arg("--port")
            .arg("0")
            .arg("--token")
            .arg(&token)
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .stdin(Stdio::null())
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONUNBUFFERED", "1");

        if synthetic {
            cmd.arg("--synthetic");
        }
        if no_poll {
            cmd.arg("--no-poll");
        }
        if let Some(dir) = cwd {
            cmd.current_dir(&dir);
            cmd.env("PYTHONPATH", &dir);
        }

        #[cfg(windows)]
        {
            const CREATE_NO_WINDOW: u32 = 0x08000000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }

        let mut child = cmd
            .spawn()
            .with_context(|| format!("Failed to spawn TUPAQ engine ({program:?})"))?;

        let stdout = child
            .stdout
            .take()
            .ok_or_else(|| anyhow!("Engine stdout was not captured"))?;
        let stderr = child.stderr.take();
        let stderr_buf = std::sync::Arc::new(std::sync::Mutex::new(String::new()));
        if let Some(err_pipe) = stderr {
            let buf_clone = stderr_buf.clone();
            tokio::spawn(async move {
                let mut err_reader = BufReader::new(err_pipe).lines();
                while let Ok(Some(line)) = err_reader.next_line().await {
                    if let Ok(mut g) = buf_clone.lock() {
                        g.push_str(&line);
                        g.push('\n');
                        if g.len() > 4096 {
                            let excess = g.len() - 4096;
                            g.drain(0..excess);
                        }
                    }
                }
            });
        }

        let mut reader = BufReader::new(stdout).lines();
        let ready = tokio::time::timeout(Duration::from_secs(60), async {
            while let Some(line) = reader.next_line().await? {
                if let Some(idx) = line.find("TUPAQ_BRIDGE_READY ") {
                    let json_part = &line[idx + "TUPAQ_BRIDGE_READY ".len()..];
                    let parsed: BridgeReadyLine = serde_json::from_str(json_part)
                        .context("Invalid TUPAQ_BRIDGE_READY JSON")?;
                    return Ok::<BridgeReadyLine, anyhow::Error>(parsed);
                }
            }
            let err_tail = stderr_buf.lock().map(|g| g.clone()).unwrap_or_default();
            Err(anyhow!("TUPAQ engine exited before signalling ready.\n{err_tail}"))
        })
        .await
        .map_err(|_| {
            let err_tail = stderr_buf.lock().map(|g| g.clone()).unwrap_or_default();
            anyhow!("Timed out waiting for TUPAQ USB/AFC engine.\n{err_tail}")
        })??;

        // Drain remaining stdout so the child pipe never blocks.
        tokio::spawn(async move {
            while let Ok(Some(_)) = reader.next_line().await {}
        });

        Ok(Self {
            child,
            config: BridgeConfig {
                base_url: format!("http://127.0.0.1:{}", ready.port),
                token: ready.token,
                version: ready.version,
            },
        })
    }

    pub async fn shutdown(&mut self, client: &BridgeClient) {
        let _ = client.post_json("/api/shutdown", json!({})).await;
        tokio::time::sleep(Duration::from_millis(250)).await;
        let _ = self.child.kill().await;
    }
}

fn resolve_engine_command(repo_root: Option<&Path>) -> (PathBuf, Vec<String>, Option<PathBuf>) {
    let exe_name = if cfg!(windows) {
        "tupaq-engine.exe"
    } else {
        "tupaq-engine"
    };

    if let Ok(current_exe) = std::env::current_exe() {
        if let Some(exe_dir) = current_exe.parent() {
            let candidates = [
                exe_dir.join("engine").join("tupaq-engine").join(exe_name),
                exe_dir.join("engine").join(exe_name),
                exe_dir.join("..").join("Resources").join("engine").join("tupaq-engine").join(exe_name),
                exe_dir.join("..").join("Resources").join("engine").join(exe_name),
            ];
            for c in candidates {
                if c.is_file() {
                    return (c, Vec::new(), None);
                }
            }
        }
    }

    let root = repo_root
        .map(Path::to_path_buf)
        .unwrap_or_else(|| std::env::current_dir().unwrap_or_else(|_| PathBuf::from(".")));

    if std::env::var("TUPAQ_USE_FROZEN_ENGINE").ok().as_deref() == Some("1") {
        let local_dir = root.join("dist-engine").join("tupaq-engine").join(exe_name);
        if local_dir.is_file() {
            return (local_dir, Vec::new(), None);
        }
    }

    let python = std::env::var("TUPAQ_PYTHON").unwrap_or_else(|_| {
        if cfg!(windows) {
            "python".into()
        } else {
            "python3".into()
        }
    });
    (
        PathBuf::from(python),
        vec!["-m".into(), "importios.bridge_server".into()],
        Some(root),
    )
}

#[derive(Clone)]
pub struct BridgeClient {
    http: reqwest::Client,
    config: BridgeConfig,
}

impl BridgeClient {
    pub fn new(config: BridgeConfig) -> Self {
        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs(30))
            .build()
            .expect("reqwest client");
        Self { http, config }
    }

    pub fn artwork_url(&self, source: &str, track_id: &str) -> String {
        format!(
            "{}/api/artwork/{}/{}?token={}",
            self.config.base_url,
            urlencoding::encode(source),
            urlencoding::encode(track_id),
            urlencoding::encode(&self.config.token),
        )
    }

    pub async fn get_state(&self) -> Result<AppStateSnapshot> {
        let resp = self
            .http
            .get(format!("{}/api/state", self.config.base_url))
            .header("X-Tupaq-Token", &self.config.token)
            .send()
            .await?;
        let status = resp.status();
        if !status.is_success() {
            let text = resp.text().await.unwrap_or_default();
            return Err(anyhow!("HTTP {status}: {text}"));
        }
        Ok(resp.json::<AppStateSnapshot>().await?)
    }

    pub async fn post_json(&self, path: &str, body: Value) -> Result<Value> {
        let resp = self
            .http
            .post(format!("{}{}", self.config.base_url, path))
            .header("X-Tupaq-Token", &self.config.token)
            .json(&body)
            .send()
            .await?;
        let status = resp.status();
        let val: Value = resp.json().await.unwrap_or_else(|_| json!({}));
        if !status.is_success() {
            let msg = val
                .get("error")
                .and_then(|v| v.as_str())
                .map(str::to_string)
                .unwrap_or_else(|| format!("HTTP {status}"));
            return Err(anyhow!(msg));
        }
        Ok(val)
    }

    pub async fn refresh_library(&self) -> Result<Value> {
        self.post_json("/api/library/refresh", json!({})).await
    }

    pub async fn add_queue_paths(&self, paths: Vec<String>) -> Result<Value> {
        self.post_json("/api/queue/add", json!({ "paths": paths })).await
    }

    pub async fn remove_queue_tracks(&self, track_ids: Vec<String>, duplicates_only: bool) -> Result<Value> {
        self.post_json(
            "/api/queue/remove",
            json!({ "trackIds": track_ids, "duplicatesOnly": duplicates_only }),
        )
        .await
    }

    pub async fn start_transfer(&self, mode: &str, options: Value) -> Result<Value> {
        self.post_json("/api/transfer/start", json!({ "mode": mode, "options": options }))
            .await
    }

    pub async fn pause_or_resume_transfer(&self) -> Result<Value> {
        self.post_json("/api/transfer/pause", json!({})).await
    }

    pub async fn cancel_transfer(&self) -> Result<Value> {
        self.post_json("/api/transfer/cancel", json!({})).await
    }

    pub async fn app_action(
        &self,
        action: &str,
        bundle_id: &str,
        relative: &str,
        payload: Value,
    ) -> Result<Value> {
        self.post_json(
            "/api/apps/action",
            json!({
                "action": action,
                "bundleId": bundle_id,
                "relative": relative,
                "payload": payload,
            }),
        )
        .await
    }

    pub async fn update_settings(&self, patch: Value) -> Result<Value> {
        self.post_json("/api/settings", patch).await
    }

    pub async fn check_updates(&self) -> Result<Value> {
        self.post_json("/api/updates/check", json!({})).await
    }

    pub async fn clear_logs(&self) -> Result<Value> {
        self.post_json("/api/logs/clear", json!({})).await
    }

    pub async fn toggle_player(&self, source: &str, track_id: &str) -> Result<Value> {
        self.post_json("/api/player/toggle", json!({ "source": source, "trackId": track_id }))
            .await
    }

    pub async fn fetch_artwork_bytes(&self, source: &str, track_id: &str) -> Result<Vec<u8>> {
        let url = self.artwork_url(source, track_id);
        let resp = self
            .http
            .get(&url)
            .header("X-Tupaq-Token", &self.config.token)
            .send()
            .await?;
        if !resp.status().is_success() {
            return Err(anyhow!("Artwork HTTP {}", resp.status()));
        }
        Ok(resp.bytes().await?.to_vec())
    }

    pub fn spawn_event_stream(&self, rt: &tokio::runtime::Handle) -> mpsc::UnboundedReceiver<BridgeEvent> {
        let (tx, rx) = mpsc::unbounded_channel();
        let url = format!(
            "{}/api/events?token={}",
            self.config.base_url,
            urlencoding::encode(&self.config.token)
        );
        let http = reqwest::Client::new();

        rt.spawn(async move {
            let Ok(resp) = http.get(&url).send().await else {
                let _ = tx.send(BridgeEvent::Disconnected("SSE connection failed".into()));
                return;
            };
            let mut stream = resp.bytes_stream();
            let mut buf = String::new();
            let mut event_name = String::new();
            let mut data_buf = String::new();

            while let Some(chunk_res) = stream.next().await {
                let Ok(chunk) = chunk_res else {
                    break;
                };
                buf.push_str(&String::from_utf8_lossy(&chunk));
                while let Some(pos) = buf.find('\n') {
                    let line = buf[..pos].trim_end_matches('\r').to_string();
                    buf.drain(..=pos);
                    if line.is_empty() {
                        if !data_buf.is_empty() {
                            dispatch_sse(&tx, &event_name, &data_buf);
                        }
                        event_name.clear();
                        data_buf.clear();
                    } else if let Some(ev) = line.strip_prefix("event:") {
                        event_name = ev.trim().to_string();
                    } else if let Some(d) = line.strip_prefix("data:") {
                        if !data_buf.is_empty() {
                            data_buf.push('\n');
                        }
                        data_buf.push_str(d.trim_start());
                    }
                }
            }
            let _ = tx.send(BridgeEvent::Disconnected("SSE stream closed".into()));
        });

        rx
    }
}

fn dispatch_sse(tx: &mpsc::UnboundedSender<BridgeEvent>, event: &str, data: &str) {
    match event {
        "state" => {
            if let Ok(snap) = serde_json::from_str::<AppStateSnapshot>(data) {
                let _ = tx.send(BridgeEvent::State(Box::new(snap)));
            }
        }
        "log" => {
            if let Ok(entry) = serde_json::from_str::<LogEntry>(data) {
                let _ = tx.send(BridgeEvent::Log(entry));
            }
        }
        "transfer_progress" => {
            if let Ok(prog) = serde_json::from_str::<ProgressInfo>(data) {
                let _ = tx.send(BridgeEvent::TransferProgress(prog));
            }
        }
        "app_progress" => {
            if let Ok(prog) = serde_json::from_str::<ProgressInfo>(data) {
                let _ = tx.send(BridgeEvent::AppProgress(prog));
            }
        }
        "toast" => {
            if let Ok(toast) = serde_json::from_str::<ToastMessage>(data) {
                let _ = tx.send(BridgeEvent::Toast(toast));
            }
        }
        "artwork" => {
            let _ = tx.send(BridgeEvent::ArtworkUpdated);
        }
        "settings" => {
            if let Ok(settings) = serde_json::from_str::<SettingsState>(data) {
                let _ = tx.send(BridgeEvent::Settings(settings));
            }
        }
        _ => {}
    }
}
