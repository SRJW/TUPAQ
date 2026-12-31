//! Native GPU Liquid Glass desktop UI for TUPAQ using rust-glass.

use parking_lot::Mutex;
use rust_glass::prelude::*;
use rust_glass::widgets::list::nav_list;
use rust_glass::Waker;
use serde_json::json;
use std::collections::{HashMap, HashSet};
use std::path::PathBuf;
use std::sync::Arc;
use tokio::runtime::Handle;
use tokio::sync::mpsc;
use tupaq_audio::NativeAudioPlayer;
use tupaq_bridge::{BridgeClient, BridgeEvent};
use tupaq_core::{
    format_bytes, format_duration, AppStateSnapshot, LibraryTrack, SettingsState,
};

const BRAND_LOGO_PNG: &[u8] = include_bytes!("../../../importios/assets/tupaq.png");

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Tab {
    Library,
    Import,
    Apps,
    Diagnostics,
    Settings,
}

impl Tab {
    fn all() -> &'static [(Icon, &'static str)] {
        &[
            (Icon::Music, "Biblioteca"),
            (Icon::Download, "Importar"),
            (Icon::Folder, "Archivos de apps"),
            (Icon::Flash, "Diagnóstico"),
            (Icon::Gear, "Preferencias"),
        ]
    }

    fn from_index(idx: usize) -> Self {
        match idx {
            0 => Tab::Library,
            1 => Tab::Import,
            2 => Tab::Apps,
            3 => Tab::Diagnostics,
            _ => Tab::Settings,
        }
    }

    fn to_index(self) -> usize {
        match self {
            Tab::Library => 0,
            Tab::Import => 1,
            Tab::Apps => 2,
            Tab::Diagnostics => 3,
            Tab::Settings => 4,
        }
    }
}

pub enum UiCommand {
    RefreshLibrary,
    AddQueuePaths(Vec<String>),
    RemoveQueueTracks { ids: Vec<String>, duplicates_only: bool },
    StartTransfer { mode: String, options: serde_json::Value },
    PauseOrResumeTransfer,
    CancelTransfer,
    AppAction { action: String, bundle_id: String, relative: String, payload: serde_json::Value },
    TogglePreview { source: String, track_id: String, local_path: Option<String> },
    UpdateSettings(serde_json::Value),
    CheckUpdates,
    ClearLogs,
}

struct DecodedImage {
    key: String,
    width: u32,
    height: u32,
    rgba: Vec<u8>,
}

pub struct TupaqUiState {
    pub snapshot: AppStateSnapshot,
    pub active_tab: Tab,
    pub search_query: String,
    pub format_filter: String,
    pub selected_library_ids: HashSet<String>,
    pub selected_app_paths: HashSet<String>,
    pub toasts: Vec<(Icon, String)>,
    pending_images: Vec<DecodedImage>,
    requested_art: HashSet<String>,
}

impl TupaqUiState {
    pub fn new(initial: AppStateSnapshot) -> Self {
        Self {
            snapshot: initial,
            active_tab: Tab::Library,
            search_query: String::new(),
            format_filter: "ALL".into(),
            selected_library_ids: HashSet::new(),
            selected_app_paths: HashSet::new(),
            toasts: Vec::new(),
            pending_images: Vec::new(),
            requested_art: HashSet::new(),
        }
    }
}

pub struct TupaqGlassApp {
    pub state: Arc<Mutex<TupaqUiState>>,
    pub bridge: BridgeClient,
    pub player: Arc<NativeAudioPlayer>,
    pub rt: Handle,
    pub event_rx: mpsc::UnboundedReceiver<BridgeEvent>,
    pub waker: Arc<Mutex<Option<Waker>>>,
    pub logo_image: Option<ImageId>,
    pub art_images: HashMap<String, ImageId>,
}

impl TupaqGlassApp {
    pub fn new(
        initial: AppStateSnapshot,
        bridge: BridgeClient,
        player: Arc<NativeAudioPlayer>,
        rt: Handle,
    ) -> Self {
        let event_rx = bridge.spawn_event_stream(&rt);
        Self {
            state: Arc::new(Mutex::new(TupaqUiState::new(initial))),
            bridge,
            player,
            rt,
            event_rx,
            waker: Arc::new(Mutex::new(None)),
            logo_image: None,
            art_images: HashMap::new(),
        }
    }

    fn wake(&self) {
        if let Some(w) = self.waker.lock().as_ref() {
            w.wake();
        }
    }

    fn run_async<F>(&self, fut: F)
    where
        F: std::future::Future<Output = anyhow::Result<serde_json::Value>> + Send + 'static,
    {
        let state = self.state.clone();
        let waker = self.waker.clone();
        self.rt.spawn(async move {
            if let Err(err) = fut.await {
                state.lock().toasts.push((Icon::Close, err.to_string()));
                if let Some(w) = waker.lock().as_ref() {
                    w.wake();
                }
            }
        });
    }

    fn request_artwork(&self, source: &str, track_id: &str) {
        let key = format!("{source}:{track_id}");
        if self.art_images.contains_key(&key) {
            return;
        }
        {
            let mut st = self.state.lock();
            if st.requested_art.contains(&key) {
                return;
            }
            st.requested_art.insert(key.clone());
        }

        let bridge = self.bridge.clone();
        let state = self.state.clone();
        let waker = self.waker.clone();
        let src = source.to_string();
        let tid = track_id.to_string();

        self.rt.spawn(async move {
            if let Ok(bytes) = bridge.fetch_artwork_bytes(&src, &tid).await {
                if let Ok(img) = image::load_from_memory(&bytes) {
                    let resized = img.resize_to_fill(72, 72, image::imageops::FilterType::Triangle);
                    let rgba = resized.to_rgba8();
                    state.lock().pending_images.push(DecodedImage {
                        key,
                        width: rgba.width(),
                        height: rgba.height(),
                        rgba: rgba.into_raw(),
                    });
                    if let Some(w) = waker.lock().as_ref() {
                        w.wake();
                    }
                }
            }
        });
    }

    fn drain_events(&mut self, ctx: &mut Context) {
        while let Ok(ev) = self.event_rx.try_recv() {
            let mut st = self.state.lock();
            match ev {
                BridgeEvent::State(snap) => {
                    st.snapshot = *snap;
                }
                BridgeEvent::Log(entry) => {
                    st.snapshot.logs.push(entry);
                    if st.snapshot.logs.len() > 120 {
                        let excess = st.snapshot.logs.len() - 120;
                        st.snapshot.logs.drain(0..excess);
                    }
                }
                BridgeEvent::TransferProgress(prog) => {
                    st.snapshot.transfer.active = true;
                    if let Some(m) = &prog.mode {
                        st.snapshot.transfer.mode = m.clone();
                    }
                    if let Some(p) = prog.phase {
                        st.snapshot.transfer.phase = p;
                    }
                    st.snapshot.transfer.progress = prog;
                }
                BridgeEvent::AppProgress(prog) => {
                    st.snapshot.apps.busy = true;
                    st.snapshot.apps.progress = prog;
                }
                BridgeEvent::Toast(t) => {
                    let icon = match t.kind.as_str() {
                        "success" => Icon::Check,
                        "error" => Icon::Close,
                        _ => Icon::Info,
                    };
                    ctx.toast(Some(icon), t.body);
                }
                BridgeEvent::Settings(settings) => {
                    st.snapshot.settings = settings;
                }
                BridgeEvent::ArtworkUpdated => {
                    st.requested_art.clear();
                }
                BridgeEvent::Disconnected(_) => {}
            }
        }

        let (pending_toasts, pending_imgs) = {
            let mut st = self.state.lock();
            (
                st.toasts.drain(..).collect::<Vec<_>>(),
                st.pending_images.drain(..).collect::<Vec<_>>(),
            )
        };
        for (icon, msg) in pending_toasts {
            ctx.toast(Some(icon), msg);
        }
        for img in pending_imgs {
            let id = ctx.add_image(img.width, img.height, img.rgba);
            self.art_images.insert(img.key, id);
        }
    }

    fn apply_theme(&self, ctx: &mut Context, settings: &SettingsState) {
        ctx.theme.dark = settings.theme != "light";
        // TUPAQ warm orange / terracotta accent
        ctx.theme.accent = Color::rgba(0.98, 0.45, 0.09, 1.0);
        ctx.theme.title_size = 20.0;
        ctx.theme.body_size = 13.5;
        ctx.theme.caption_size = 11.5;
        ctx.theme.control_height = 32.0;
        ctx.theme.spacing = 10.0;
        ctx.theme.glass_tint = if settings.reduce_transparency || settings.glass_mode == "off" {
            0.92
        } else {
            (settings.glass_frost / 28.0).clamp(0.15, 0.65)
        };
    }

    fn send_cmd(&self, cmd: UiCommand) {
        let bridge = self.bridge.clone();
        match cmd {
            UiCommand::RefreshLibrary => {
                self.run_async(async move { bridge.refresh_library().await });
            }
            UiCommand::AddQueuePaths(paths) => {
                self.run_async(async move { bridge.add_queue_paths(paths).await });
            }
            UiCommand::RemoveQueueTracks { ids, duplicates_only } => {
                self.run_async(async move { bridge.remove_queue_tracks(ids, duplicates_only).await });
            }
            UiCommand::StartTransfer { mode, options } => {
                self.run_async(async move { bridge.start_transfer(&mode, options).await });
            }
            UiCommand::PauseOrResumeTransfer => {
                self.run_async(async move { bridge.pause_or_resume_transfer().await });
            }
            UiCommand::CancelTransfer => {
                self.run_async(async move { bridge.cancel_transfer().await });
            }
            UiCommand::AppAction { action, bundle_id, relative, payload } => {
                self.run_async(async move { bridge.app_action(&action, &bundle_id, &relative, payload).await });
            }
            UiCommand::TogglePreview { source, track_id, local_path } => {
                if source == "queue" {
                    if let Some(p) = local_path {
                        if self.player.is_playing() && self.player.current_track_id() == track_id {
                            self.player.stop();
                            self.wake();
                            return;
                        }
                        if let Ok(tech) = self.player.play_file(track_id.clone(), &PathBuf::from(&p)) {
                            let badge = tech.quality_badge();
                            if !badge.is_empty() {
                                self.state.lock().toasts.push((Icon::Music, format!("Reproduciendo · {badge}")));
                            }
                            self.wake();
                            return;
                        }
                    }
                }
                self.player.stop();
                self.run_async(async move { bridge.toggle_player(&source, &track_id).await });
            }
            UiCommand::UpdateSettings(patch) => {
                self.run_async(async move { bridge.update_settings(patch).await });
            }
            UiCommand::CheckUpdates => {
                self.run_async(async move { bridge.check_updates().await });
            }
            UiCommand::ClearLogs => {
                self.run_async(async move { bridge.clear_logs().await });
            }
        }
    }
}

impl rust_glass::App for TupaqGlassApp {
    fn setup(&mut self, ctx: &mut Context) {
        *self.waker.lock() = ctx.waker();
        if let Ok(img) = image::load_from_memory(BRAND_LOGO_PNG) {
            let resized = img.resize_to_fill(64, 64, image::imageops::FilterType::Triangle);
            let rgba = resized.to_rgba8();
            self.logo_image = Some(ctx.add_image(rgba.width(), rgba.height(), rgba.into_raw()));
        }
        let settings = self.state.lock().snapshot.settings.clone();
        self.apply_theme(ctx, &settings);
    }

    fn file_dropped(&mut self, _ctx: &mut Context, path: &std::path::Path) {
        let path_str = path.to_string_lossy().to_string();
        self.send_cmd(UiCommand::AddQueuePaths(vec![path_str]));
        self.state.lock().active_tab = Tab::Import;
    }

    fn update(&mut self, ctx: &mut Context, _frame: &FrameInfo) {
        self.drain_events(ctx);
        let (snap, active_tab, mut search_q, fmt_filter, sel_lib, sel_app) = {
            let st = self.state.lock();
            (
                st.snapshot.clone(),
                st.active_tab,
                st.search_query.clone(),
                st.format_filter.clone(),
                st.selected_library_ids.clone(),
                st.selected_app_paths.clone(),
            )
        };
        self.apply_theme(ctx, &snap.settings);

        let mut pending_cmds: Vec<UiCommand> = Vec::new();
        let mut next_tab = active_tab;
        let accent = Color::rgba(0.98, 0.45, 0.09, 1.0);

        let show_monitor = snap.settings.show_right_monitor;
        let monitor_w = if show_monitor { 250.0 } else { 0.0 };
        let screen = ctx.screen;
        let mut ui = Ui::new(ctx, 0, Id::new("tupaq_root"), screen);
        let main_w = (screen.width() - 252.0 - monitor_w).max(380.0);

        let local_playing_id = if self.player.is_playing() {
            self.player.current_track_id()
        } else {
            String::new()
        };

        ui.padded(vec2(12.0, 12.0), |ui| {
            ui.horizontal(|ui| {
                // LEFT LIQUID GLASS SIDEBAR
                ui.vertical(216.0, |ui| {
                    ui.glass_panel(Material::blur(18.0), |ui| {
                        ui.padded(vec2(12.0, 12.0), |ui| {
                            ui.horizontal_centered(|ui| {
                                if let Some(logo) = self.logo_image {
                                    ui.image(logo, vec2(28.0, 28.0), Corner::Radius(7.0));
                                }
                                ui.heading("TUPAQ");
                            });
                            ui.caption("Gestor USB de iPhone");
                            ui.separator();

                            let mut nav_idx = active_tab.to_index();
                            if nav_list(ui, &mut nav_idx, Tab::all()) {
                                next_tab = Tab::from_index(nav_idx);
                            }

                            ui.spacer();
                            ui.separator();
                            if snap.device.connected {
                                ui.label(&format!("● {}", snap.device.name));
                                ui.caption(&format!("{} canciones · USB", snap.library.tracks.len()));
                            } else {
                                ui.caption("○ Sin iPhone conectado");
                            }
                        });
                    });
                });

                ui.space(10.0);

                // CENTER WORKSPACE
                ui.vertical(main_w, |ui| {
                    // Unified Active Progress Banner
                    if let Some((label, pct)) = compute_active_progress(&snap) {
                        ui.card(|ui| {
                            ui.padded(vec2(12.0, 10.0), |ui| {
                                ui.horizontal_centered(|ui| {
                                    ui.label(&label);
                                    ui.spacer();
                                    ui.caption(&format!("{pct}%"));
                                    if snap.transfer.active || snap.apps.busy {
                                        let paused = snap.transfer.paused || snap.apps.paused;
                                        if ui.button(if paused { "Reanudar" } else { "Pausar" }).clicked() {
                                            pending_cmds.push(UiCommand::PauseOrResumeTransfer);
                                        }
                                        if ui.button("Cancelar").clicked() {
                                            pending_cmds.push(UiCommand::CancelTransfer);
                                        }
                                    }
                                });
                                ui.progress(pct as f32 / 100.0);
                            });
                        });
                        ui.space(8.0);
                    }

                    match active_tab {
                        Tab::Library => {
                            ui.horizontal_centered(|ui| {
                                ui.heading("Biblioteca musical");
                                ui.spacer();
                                if ui.button("Actualizar").clicked() {
                                    pending_cmds.push(UiCommand::RefreshLibrary);
                                }
                                if ui.button("Exportar a PC").clicked() && !sel_lib.is_empty() {
                                    if let Some(dir) = rfd::FileDialog::new().pick_folder() {
                                        pending_cmds.push(UiCommand::StartTransfer {
                                            mode: "export".into(),
                                            options: json!({
                                                "trackIds": sel_lib.iter().cloned().collect::<Vec<_>>(),
                                                "destination": dir.to_string_lossy().to_string(),
                                            }),
                                        });
                                    }
                                }
                                if ui.button("Eliminar").clicked() && !sel_lib.is_empty() {
                                    pending_cmds.push(UiCommand::StartTransfer {
                                        mode: "delete".into(),
                                        options: json!({
                                            "trackIds": sel_lib.iter().cloned().collect::<Vec<_>>(),
                                        }),
                                    });
                                }
                                if ui.add(Button::new("+ Añadir canciones").tinted(accent)).clicked() {
                                    next_tab = Tab::Import;
                                }
                            });

                            ui.space(8.0);
                            ui.search_field(&mut search_q, "Buscar canción, artista o álbum…");
                            ui.space(8.0);

                            let filtered = filter_library(&snap.library.tracks, &search_q, &fmt_filter);
                            for tr in filtered.iter().take(40) {
                                if tr.has_artwork {
                                    self.request_artwork("library", &tr.id);
                                }
                            }

                            ScrollArea::new().show(ui, |ui| {
                                for tr in filtered {
                                    let mut checked = sel_lib.contains(&tr.id);
                                    let is_playing = snap.player.playing && snap.player.track_id == tr.id;
                                    ui.horizontal_centered(|ui| {
                                        if ui.checkbox(&mut checked, "").clicked() {
                                            let mut st = self.state.lock();
                                            if checked {
                                                st.selected_library_ids.insert(tr.id.clone());
                                            } else {
                                                st.selected_library_ids.remove(&tr.id);
                                            }
                                        }
                                        if let Some(img) = self.art_images.get(&format!("library:{}", tr.id)) {
                                            ui.image(*img, vec2(32.0, 32.0), Corner::Radius(6.0));
                                        }
                                        ui.label(&tr.title);
                                        ui.caption(&format!("{} · {}", tr.artist, tr.album));
                                        ui.spacer();
                                        ui.caption(&tr.format_label);
                                        ui.caption(&format_duration(tr.duration));
                                        ui.caption(&format_bytes(tr.size));
                                        if ui.button(if is_playing { "❚❚" } else { "▶" }).clicked() {
                                            pending_cmds.push(UiCommand::TogglePreview {
                                                source: "library".into(),
                                                track_id: tr.id.clone(),
                                                local_path: None,
                                            });
                                        }
                                    });
                                }
                            });
                        }
                        Tab::Import => {
                            ui.horizontal_centered(|ui| {
                                ui.heading("Importar música al iPhone");
                                ui.spacer();
                                if ui.button("Elegir archivos…").clicked() {
                                    if let Some(files) = rfd::FileDialog::new().pick_files() {
                                        let paths = files.into_iter().map(|p| p.to_string_lossy().to_string()).collect();
                                        pending_cmds.push(UiCommand::AddQueuePaths(paths));
                                    }
                                }
                                if ui.button("Elegir carpeta…").clicked() {
                                    if let Some(dir) = rfd::FileDialog::new().pick_folder() {
                                        pending_cmds.push(UiCommand::AddQueuePaths(vec![dir.to_string_lossy().to_string()]));
                                    }
                                }
                                if ui.button("Quitar repetidas").clicked() {
                                    pending_cmds.push(UiCommand::RemoveQueueTracks { ids: vec![], duplicates_only: true });
                                }
                                if ui.button("Vaciar").clicked() && !snap.queue.tracks.is_empty() {
                                    let ids = snap.queue.tracks.iter().map(|t| t.id.clone()).collect();
                                    pending_cmds.push(UiCommand::RemoveQueueTracks { ids, duplicates_only: false });
                                }
                                if ui.add(Button::new("Importar al iPhone").tinted(accent)).clicked() && !snap.queue.tracks.is_empty() {
                                    pending_cmds.push(UiCommand::StartTransfer {
                                        mode: "import".into(),
                                        options: json!({}),
                                    });
                                }
                            });
                            ui.space(8.0);
                            for qt in snap.queue.tracks.iter().take(40) {
                                if qt.has_artwork {
                                    self.request_artwork("queue", &qt.id);
                                }
                            }
                            ScrollArea::new().show(ui, |ui| {
                                for qt in &snap.queue.tracks {
                                    let is_playing = local_playing_id == qt.id
                                        || (snap.player.playing && snap.player.track_id == qt.id);
                                    ui.horizontal_centered(|ui| {
                                        if let Some(img) = self.art_images.get(&format!("queue:{}", qt.id)) {
                                            ui.image(*img, vec2(32.0, 32.0), Corner::Radius(6.0));
                                        }
                                        ui.label(&qt.title);
                                        ui.caption(&format!("{} · {}", qt.artist, qt.album));
                                        ui.spacer();
                                        ui.caption(&qt.format);
                                        ui.caption(&format_duration(qt.duration));
                                        ui.caption(&format_bytes(qt.size));
                                        if ui.button(if is_playing { "❚❚" } else { "▶" }).clicked() {
                                            pending_cmds.push(UiCommand::TogglePreview {
                                                source: "queue".into(),
                                                track_id: qt.id.clone(),
                                                local_path: Some(qt.path.clone()),
                                            });
                                        }
                                    });
                                }
                            });
                        }
                        Tab::Apps => {
                            ui.horizontal_centered(|ui| {
                                ui.heading("Archivos de apps (iOS)");
                                ui.spacer();
                                if ui.button("Listar apps").clicked() {
                                    pending_cmds.push(UiCommand::AppAction {
                                        action: "list_apps".into(),
                                        bundle_id: String::new(),
                                        relative: String::new(),
                                        payload: json!({}),
                                    });
                                }
                                if ui.button("Subir archivos…").clicked() && !snap.apps.current_bundle.is_empty() {
                                    if let Some(files) = rfd::FileDialog::new().pick_files() {
                                        let local_paths: Vec<_> = files.into_iter().map(|p| p.to_string_lossy().to_string()).collect();
                                        pending_cmds.push(UiCommand::AppAction {
                                            action: "upload".into(),
                                            bundle_id: snap.apps.current_bundle.clone(),
                                            relative: snap.apps.current_path.clone(),
                                            payload: json!({ "localPaths": local_paths, "conflictPolicy": "skip" }),
                                        });
                                    }
                                }
                                if ui.button("Exportar").clicked() && !sel_app.is_empty() {
                                    if let Some(dir) = rfd::FileDialog::new().pick_folder() {
                                        pending_cmds.push(UiCommand::AppAction {
                                            action: "export".into(),
                                            bundle_id: snap.apps.current_bundle.clone(),
                                            relative: snap.apps.current_path.clone(),
                                            payload: json!({
                                                "paths": sel_app.iter().cloned().collect::<Vec<_>>(),
                                                "destination": dir.to_string_lossy().to_string(),
                                                "conflictPolicy": "skip",
                                            }),
                                        });
                                    }
                                }
                                if ui.add(Button::new("Enviar a Música").tinted(accent)).clicked() && !sel_app.is_empty() {
                                    pending_cmds.push(UiCommand::AppAction {
                                        action: "stage_music".into(),
                                        bundle_id: snap.apps.current_bundle.clone(),
                                        relative: snap.apps.current_path.clone(),
                                        payload: json!({
                                            "paths": sel_app.iter().cloned().collect::<Vec<_>>(),
                                        }),
                                    });
                                    next_tab = Tab::Import;
                                }
                            });

                            if !snap.apps.apps.is_empty() {
                                ui.space(6.0);
                                ui.horizontal_centered(|ui| {
                                    for app_item in snap.apps.apps.iter().take(6) {
                                        let label = if app_item.bundle_id == snap.apps.current_bundle {
                                            format!("● {}", app_item.name)
                                        } else {
                                            app_item.name.clone()
                                        };
                                        if ui.button(&label).clicked() {
                                            pending_cmds.push(UiCommand::AppAction {
                                                action: "list_folder".into(),
                                                bundle_id: app_item.bundle_id.clone(),
                                                relative: String::new(),
                                                payload: json!({}),
                                            });
                                        }
                                    }
                                });
                            }

                            if !snap.apps.breadcrumbs.is_empty() {
                                ui.space(4.0);
                                ui.horizontal_centered(|ui| {
                                    for crumb in &snap.apps.breadcrumbs {
                                        if ui.button(&crumb.label).clicked() {
                                            pending_cmds.push(UiCommand::AppAction {
                                                action: "list_folder".into(),
                                                bundle_id: snap.apps.current_bundle.clone(),
                                                relative: crumb.path.clone(),
                                                payload: json!({}),
                                            });
                                        }
                                    }
                                });
                            }

                            ui.space(8.0);
                            ScrollArea::new().show(ui, |ui| {
                                for entry in &snap.apps.entries {
                                    let mut checked = sel_app.contains(&entry.relative);
                                    ui.horizontal_centered(|ui| {
                                        if ui.checkbox(&mut checked, "").clicked() {
                                            let mut st = self.state.lock();
                                            if checked {
                                                st.selected_app_paths.insert(entry.relative.clone());
                                            } else {
                                                st.selected_app_paths.remove(&entry.relative);
                                            }
                                        }
                                        ui.label(&entry.name);
                                        ui.spacer();
                                        if entry.kind == "dir" {
                                            if ui.button("Abrir").clicked() {
                                                pending_cmds.push(UiCommand::AppAction {
                                                    action: "list_folder".into(),
                                                    bundle_id: snap.apps.current_bundle.clone(),
                                                    relative: entry.relative.clone(),
                                                    payload: json!({}),
                                                });
                                            }
                                        } else {
                                            ui.caption(&format_bytes(entry.size));
                                            if entry.is_audio && ui.button("Enviar a Música").clicked() {
                                                pending_cmds.push(UiCommand::AppAction {
                                                    action: "stage_music".into(),
                                                    bundle_id: snap.apps.current_bundle.clone(),
                                                    relative: snap.apps.current_path.clone(),
                                                    payload: json!({ "paths": [entry.relative.clone()] }),
                                                });
                                                next_tab = Tab::Import;
                                            }
                                        }
                                    });
                                }
                            });
                        }
                        Tab::Diagnostics => {
                            ui.horizontal_centered(|ui| {
                                ui.heading("Diagnóstico y Logs USB");
                                ui.spacer();
                                if ui.button("Limpiar logs").clicked() {
                                    pending_cmds.push(UiCommand::ClearLogs);
                                }
                            });
                            if !snap.device.last_diagnostic.is_empty() {
                                ui.space(6.0);
                                ui.card(|ui| {
                                    ui.padded(vec2(10.0, 8.0), |ui| {
                                        ui.caption(&snap.device.last_diagnostic);
                                    });
                                });
                            }
                            ui.space(8.0);
                            ScrollArea::new().show(ui, |ui| {
                                for log in snap.logs.iter().rev() {
                                    ui.caption(&format!("[{}] {} · {}", log.time, log.level, log.message));
                                }
                            });
                        }
                        Tab::Settings => {
                            ui.heading("Preferencias");
                            ui.space(8.0);
                            ScrollArea::new().show(ui, |ui| {
                                ui.card(|ui| {
                                    ui.padded(vec2(12.0, 10.0), |ui| {
                                        ui.subheading("Apariencia y Liquid Glass");
                                        ui.space(6.0);
                                        let mut theme_idx = match snap.settings.theme.as_str() {
                                            "light" => 0,
                                            "dark" => 1,
                                            _ => 2,
                                        };
                                        if ui.segmented(&mut theme_idx, &["Claro", "Oscuro", "Sistema"]).clicked() {
                                            let val = ["light", "dark", "system"][theme_idx];
                                            pending_cmds.push(UiCommand::UpdateSettings(json!({ "theme": val })));
                                        }
                                        ui.space(6.0);
                                        let mut glass_idx = match snap.settings.glass_mode.as_str() {
                                            "clear" => 0,
                                            "frosted" => 1,
                                            _ => 2,
                                        };
                                        if ui.segmented(&mut glass_idx, &["Clear", "Frosted", "Off"]).clicked() {
                                            let val = ["clear", "frosted", "off"][glass_idx];
                                            pending_cmds.push(UiCommand::UpdateSettings(json!({ "glassMode": val })));
                                        }
                                        ui.space(6.0);
                                        let mut frost = snap.settings.glass_frost;
                                        ui.caption(&format!("Intensidad Frost: {:.0} px", frost));
                                        if ui.slider(&mut frost, 0.0..=28.0).changed() {
                                            pending_cmds.push(UiCommand::UpdateSettings(json!({ "glassFrost": frost })));
                                        }
                                    });
                                });

                                ui.space(8.0);
                                ui.card(|ui| {
                                    ui.padded(vec2(12.0, 10.0), |ui| {
                                        ui.subheading("Música y Transferencias");
                                        ui.space(6.0);
                                        let mut conv = snap.settings.convert_audio;
                                        if ui.toggle(&mut conv, "Convertir FLAC/OGG/Opus a M4A automáticamente").clicked() {
                                            pending_cmds.push(UiCommand::UpdateSettings(json!({ "convertAudio": conv })));
                                        }
                                        let mut art = snap.settings.import_artwork;
                                        if ui.toggle(&mut art, "Importar carátulas al iPhone").clicked() {
                                            pending_cmds.push(UiCommand::UpdateSettings(json!({ "importArtwork": art })));
                                        }
                                        let mut lyr = snap.settings.import_lyrics;
                                        if ui.toggle(&mut lyr, "Importar letras integradas").clicked() {
                                            pending_cmds.push(UiCommand::UpdateSettings(json!({ "importLyrics": lyr })));
                                        }
                                        let mut monitor = snap.settings.show_right_monitor;
                                        if ui.toggle(&mut monitor, "Mostrar panel Live iPhone Monitor").clicked() {
                                            pending_cmds.push(UiCommand::UpdateSettings(json!({ "showRightMonitor": monitor })));
                                        }
                                        let mut logs_on = snap.settings.show_live_logs;
                                        if ui.toggle(&mut logs_on, "Mostrar consola Live Transfer & USB Logs").clicked() {
                                            pending_cmds.push(UiCommand::UpdateSettings(json!({ "showLiveLogs": logs_on })));
                                        }
                                    });
                                });

                                ui.space(8.0);
                                if ui.button("Buscar actualizaciones").clicked() {
                                    pending_cmds.push(UiCommand::CheckUpdates);
                                }
                            });
                        }
                    }

                    // Bottom Live Transfer & USB Logs Console
                    if snap.settings.show_live_logs && active_tab != Tab::Settings && active_tab != Tab::Diagnostics {
                        ui.space(8.0);
                        ui.card(|ui| {
                            ui.padded(vec2(10.0, 8.0), |ui| {
                                ui.horizontal_centered(|ui| {
                                    ui.caption("Live Transfer & USB Logs");
                                    ui.spacer();
                                    if ui.button("Limpiar").clicked() {
                                        pending_cmds.push(UiCommand::ClearLogs);
                                    }
                                });
                                for log in snap.logs.iter().rev().take(3) {
                                    ui.caption(&format!("[{}] {}", log.time, log.message));
                                }
                            });
                        });
                    }
                });

                // RIGHT FLOATING LIVE IPHONE MONITOR RAIL
                if show_monitor {
                    ui.space(10.0);
                    ui.vertical(monitor_w, |ui| {
                        ui.glass_panel(Material::blur(16.0), |ui| {
                            ui.padded(vec2(12.0, 12.0), |ui| {
                                ui.subheading("Live iPhone Monitor");
                                ui.separator();
                                if snap.device.connected {
                                    ui.label(&format!("● {}", snap.device.name));
                                    let model = snap.device.details.get("model").and_then(|v| v.as_str()).unwrap_or("iPhone");
                                    let ios = snap.device.details.get("ios_version").and_then(|v| v.as_str()).unwrap_or("");
                                    ui.caption(&format!("{model} · iOS {ios}"));
                                    ui.space(6.0);
                                    ui.caption(&format!("Catálogo Música: {} canciones", snap.library.tracks.len()));
                                    ui.caption(&format!("Archivos de apps: {} apps", snap.apps.apps.len()));
                                    if let Some(free) = snap.device.details.get("free_bytes").and_then(|v| v.as_u64()) {
                                        ui.caption(&format!("Espacio libre: {}", format_bytes(free)));
                                    }
                                } else {
                                    ui.caption("Conecta tu iPhone por USB para ver telemetría en vivo.");
                                }
                                ui.spacer();
                                ui.horizontal_centered(|ui| {
                                    if ui.button("Actualizar").clicked() {
                                        pending_cmds.push(UiCommand::RefreshLibrary);
                                    }
                                    if ui.button("Diagnóstico").clicked() {
                                        next_tab = Tab::Diagnostics;
                                    }
                                });
                            });
                        });
                    });
                }
            });
        });

        {
            let mut st = self.state.lock();
            st.active_tab = next_tab;
            st.search_query = search_q;
        }
        for cmd in pending_cmds {
            self.send_cmd(cmd);
        }
    }
}

fn compute_active_progress(snap: &AppStateSnapshot) -> Option<(String, u64)> {
    if snap.transfer.active {
        let total = snap.transfer.progress.total.max(1);
        let pct = ((snap.transfer.progress.value * 100) / total).min(100);
        let label = if snap.transfer.progress.label.is_empty() {
            "Procesando transferencia…".into()
        } else {
            snap.transfer.progress.label.clone()
        };
        return Some((label, pct));
    }
    if snap.apps.busy {
        let total = snap.apps.progress.total.max(1);
        let pct = ((snap.apps.progress.value * 100) / total).min(100);
        let label = if snap.apps.progress.label.is_empty() {
            "Procesando archivos del iPhone…".into()
        } else {
            snap.apps.progress.label.clone()
        };
        return Some((label, pct));
    }
    if snap.queue.preparing {
        let total = snap.queue.progress.total.max(1);
        let pct = ((snap.queue.progress.done * 100) / total).min(100);
        let label = if snap.queue.progress.label.is_empty() {
            "Preparando archivos de música…".into()
        } else {
            snap.queue.progress.label.clone()
        };
        return Some((label, pct));
    }
    if snap.device.library_loading {
        return Some(("Leyendo catálogo musical del iPhone por USB…".into(), 0));
    }
    None
}

fn filter_library<'a>(tracks: &'a [LibraryTrack], query: &str, format_filter: &str) -> Vec<&'a LibraryTrack> {
    let q = query.trim().to_lowercase();
    tracks
        .iter()
        .filter(|tr| {
            if format_filter != "ALL" && tr.format_label != format_filter {
                return false;
            }
            if q.is_empty() {
                return true;
            }
            tr.title.to_lowercase().contains(&q)
                || tr.artist.to_lowercase().contains(&q)
                || tr.album.to_lowercase().contains(&q)
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use tupaq_bridge::BridgeConfig;

    #[test]
    fn app_new_succeeds_outside_runtime_context() {
        let rt = tokio::runtime::Builder::new_multi_thread()
            .enable_all()
            .build()
            .unwrap();
        let client = BridgeClient::new(BridgeConfig {
            base_url: "http://127.0.0.1:1".into(),
            token: "test".into(),
            version: "0.4.0".into(),
        });
        let player = Arc::new(NativeAudioPlayer::new());
        let _app = TupaqGlassApp::new(AppStateSnapshot::default(), client, player, rt.handle().clone());
    }
}
