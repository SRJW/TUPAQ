//! Shared state snapshot, models, and formatting helpers for TUPAQ.

use serde::{Deserialize, Deserializer, Serialize};
use std::collections::HashMap;

fn null_to_default<'de, D, T>(deserializer: D) -> Result<T, D::Error>
where
    T: Default + Deserialize<'de>,
    D: Deserializer<'de>,
{
    Ok(Option::<T>::deserialize(deserializer)?.unwrap_or_default())
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct AppStateSnapshot {
    pub version: String,
    pub platform: String,
    pub settings: SettingsState,
    #[serde(rename = "ffmpegDetected")]
    pub ffmpeg_detected: String,
    pub device: DeviceState,
    pub library: LibraryState,
    pub queue: QueueState,
    pub apps: AppsState,
    pub transfer: TransferState,
    pub player: PlayerState,
    pub updates: UpdateState,
    pub history: Vec<HistoryEntry>,
    pub logs: Vec<LogEntry>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct SettingsState {
    pub theme: String,
    #[serde(rename = "glassMode")]
    pub glass_mode: String,
    #[serde(rename = "glassFrost")]
    pub glass_frost: f32,
    #[serde(rename = "glassScene")]
    pub glass_scene: String,
    #[serde(rename = "reduceTransparency")]
    pub reduce_transparency: bool,
    #[serde(rename = "reduceMotion")]
    pub reduce_motion: bool,
    pub language: String,
    #[serde(rename = "autoRead")]
    pub auto_read: bool,
    #[serde(rename = "autoImport")]
    pub auto_import: bool,
    #[serde(rename = "refreshAfterTransfer")]
    pub refresh_after_transfer: bool,
    #[serde(rename = "convertAudio")]
    pub convert_audio: bool,
    #[serde(rename = "convertCodec")]
    pub convert_codec: String,
    #[serde(rename = "importArtwork")]
    pub import_artwork: bool,
    #[serde(rename = "importLyrics")]
    pub import_lyrics: bool,
    #[serde(rename = "embedArtwork")]
    pub embed_artwork: bool,
    #[serde(rename = "metadataPolicy")]
    pub metadata_policy: String,
    #[serde(rename = "exportStructure")]
    pub export_structure: String,
    #[serde(rename = "conflictPolicy")]
    pub conflict_policy: String,
    #[serde(rename = "libraryPath")]
    pub library_path: String,
    #[serde(rename = "ffmpegPath")]
    pub ffmpeg_path: String,
    #[serde(rename = "showRightMonitor")]
    pub show_right_monitor: bool,
    #[serde(rename = "showLiveLogs")]
    pub show_live_logs: bool,
}

impl Default for SettingsState {
    fn default() -> Self {
        Self {
            theme: "dark".into(),
            glass_mode: "frosted".into(),
            glass_frost: 14.0,
            glass_scene: "tupaq".into(),
            reduce_transparency: false,
            reduce_motion: false,
            language: "es".into(),
            auto_read: true,
            auto_import: false,
            refresh_after_transfer: true,
            convert_audio: false,
            convert_codec: "alac".into(),
            import_artwork: true,
            import_lyrics: true,
            embed_artwork: false,
            metadata_policy: "keep".into(),
            export_structure: "flat".into(),
            conflict_policy: "skip".into(),
            library_path: String::new(),
            ffmpeg_path: String::new(),
            show_right_monitor: true,
            show_live_logs: true,
        }
    }
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct DeviceState {
    pub connected: bool,
    pub token: String,
    pub name: String,
    pub details: HashMap<String, serde_json::Value>,
    pub error: String,
    #[serde(rename = "libraryReady")]
    pub library_ready: bool,
    #[serde(rename = "libraryLoading")]
    pub library_loading: bool,
    #[serde(rename = "lastDiagnostic")]
    pub last_diagnostic: String,
    #[serde(rename = "diagnosticResult")]
    pub diagnostic_result: Option<serde_json::Value>,
    #[serde(rename = "hasPendingRecovery")]
    pub has_pending_recovery: bool,
    #[serde(rename = "backupPath")]
    pub backup_path: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct LibraryState {
    pub tracks: Vec<LibraryTrack>,
    pub playlists: Vec<PlaylistInfo>,
    #[serde(rename = "duplicateIds")]
    pub duplicate_ids: Vec<String>,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct LibraryTrack {
    pub id: String,
    pub title: String,
    pub artist: String,
    pub album: String,
    pub format_label: String,
    #[serde(deserialize_with = "null_to_default")]
    pub duration: f64,
    #[serde(deserialize_with = "null_to_default")]
    pub size: u64,
    pub is_local: bool,
    pub usb_exists: bool,
    pub afc_path: String,
    pub has_artwork: bool,
    pub artwork_ready: bool,
    pub bitrate: Option<u64>,
    pub sample_rate: Option<u64>,
    pub track_number: Option<u64>,
    pub year: Option<u64>,
    pub genre: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct PlaylistInfo {
    pub id: String,
    pub name: String,
    pub track_ids: Vec<String>,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct QueueState {
    pub tracks: Vec<QueueTrack>,
    pub errors: Vec<String>,
    pub preparing: bool,
    pub progress: QueueProgress,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct QueueProgress {
    #[serde(deserialize_with = "null_to_default")]
    pub done: u64,
    #[serde(deserialize_with = "null_to_default")]
    pub total: u64,
    pub label: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct QueueTrack {
    pub id: String,
    pub title: String,
    pub artist: String,
    pub album: String,
    pub format: String,
    #[serde(deserialize_with = "null_to_default")]
    pub duration: f64,
    #[serde(deserialize_with = "null_to_default")]
    pub size: u64,
    pub path: String,
    pub converted_from: String,
    pub duplicate_in_phone: bool,
    pub has_artwork: bool,
    pub has_lyrics: bool,
    pub sample_rate: Option<u64>,
    pub bitrate: Option<u64>,
    pub thumbnail: Option<String>,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct AppsState {
    pub apps: Vec<AppSummary>,
    #[serde(rename = "currentBundle")]
    pub current_bundle: String,
    #[serde(rename = "currentPath")]
    pub current_path: String,
    pub breadcrumbs: Vec<BreadcrumbItem>,
    pub entries: Vec<AppEntry>,
    pub busy: bool,
    pub paused: bool,
    pub progress: ProgressInfo,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct AppSummary {
    pub bundle_id: String,
    pub name: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct BreadcrumbItem {
    pub label: String,
    pub path: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct AppEntry {
    pub name: String,
    pub relative: String,
    pub kind: String,
    #[serde(deserialize_with = "null_to_default")]
    pub size: u64,
    pub modified: String,
    pub is_audio: bool,
    pub is_image: bool,
    pub codec_label: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct TransferState {
    pub active: bool,
    pub mode: String,
    pub phase: i32,
    pub paused: bool,
    pub progress: ProgressInfo,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct ProgressInfo {
    #[serde(deserialize_with = "null_to_default")]
    pub value: u64,
    #[serde(deserialize_with = "null_to_default")]
    pub total: u64,
    pub label: String,
    #[serde(rename = "trackId")]
    pub track_id: String,
    pub mode: Option<String>,
    pub phase: Option<i32>,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct PlayerState {
    pub playing: bool,
    #[serde(rename = "trackId")]
    pub track_id: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct UpdateState {
    pub update_available: bool,
    pub current: String,
    pub latest: Option<String>,
    pub url: Option<String>,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct HistoryEntry {
    pub timestamp: String,
    pub mode: String,
    #[serde(deserialize_with = "null_to_default")]
    pub count: u64,
    pub summary: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct LogEntry {
    pub time: String,
    pub level: String,
    pub message: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct ToastMessage {
    #[serde(rename = "type")]
    pub kind: String,
    pub body: String,
}

pub fn format_duration(seconds: f64) -> String {
    if !seconds.is_finite() || seconds <= 0.0 {
        return "—".into();
    }
    let total = seconds.round() as u64;
    let mins = total / 60;
    let secs = total % 60;
    format!("{mins}:{secs:02}")
}

pub fn format_bytes(bytes: u64) -> String {
    if bytes == 0 {
        return "—".into();
    }
    const UNITS: [&str; 4] = ["B", "KB", "MB", "GB"];
    let mut val = bytes as f64;
    let mut idx = 0;
    while val >= 1024.0 && idx < UNITS.len() - 1 {
        val /= 1024.0;
        idx += 1;
    }
    if idx == 0 {
        format!("{bytes} B")
    } else {
        format!("{val:.1} {}", UNITS[idx])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn formats_duration_and_bytes() {
        assert_eq!(format_duration(0.0), "—");
        assert_eq!(format_duration(185.2), "3:05");
        assert_eq!(format_bytes(0), "—");
        assert_eq!(format_bytes(1536), "1.5 KB");
        assert_eq!(format_bytes(33 * 1024 * 1024), "33.0 MB");
    }
}
