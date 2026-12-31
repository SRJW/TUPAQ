#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

use anyhow::Result;
use std::sync::Arc;
use tracing_subscriber::EnvFilter;
use tupaq_audio::NativeAudioPlayer;
use tupaq_bridge::{BridgeClient, EngineProcess};
use tupaq_ui::TupaqGlassApp;

fn report_fatal_error(title: &str, message: &str) {
    let log_dir = std::env::var_os("LOCALAPPDATA")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(std::env::temp_dir)
        .join("TUPAQ");
    let _ = std::fs::create_dir_all(&log_dir);
    let log_path = log_dir.join("startup-error.log");
    let _ = std::fs::write(&log_path, message);

    rfd::MessageDialog::new()
        .set_level(rfd::MessageLevel::Error)
        .set_title(title)
        .set_description(format!("{message}\n\nLog: {}", log_path.display()))
        .show();
}

fn run_app() -> Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(EnvFilter::from_default_env())
        .init();

    let args: Vec<String> = std::env::args().collect();
    let synthetic = args.iter().any(|a| a == "--synthetic");
    let smoke_idx = args.iter().position(|a| a == "--smoke-report");
    let smoke_path = smoke_idx.and_then(|i| args.get(i + 1)).cloned();

    let rt = tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()?;

    let (mut engine, client, initial_state) = rt.block_on(async {
        let engine = EngineProcess::spawn(synthetic || smoke_path.is_some(), smoke_path.is_some(), None).await?;
        let client = BridgeClient::new(engine.config.clone());
        let state = client.get_state().await?;
        anyhow::Ok((engine, client, state))
    })?;

    if let Some(report_file) = smoke_path {
        if initial_state.library.tracks.is_empty() {
            anyhow::bail!("Synthetic library did not hydrate");
        }
        std::fs::write(&report_file, "rust-ui-smoke-passed")?;
        rt.block_on(engine.shutdown(&client));
        return Ok(());
    }

    let _rt_guard = rt.enter();
    let player = Arc::new(NativeAudioPlayer::new());
    let app = TupaqGlassApp::new(initial_state, client.clone(), player, rt.handle().clone());

    let options = rust_glass::Options {
        title: "TUPAQ".into(),
        size: (1280.0, 800.0),
        min_size: Some((980.0, 640.0)),
        ..Default::default()
    };

    let res = rust_glass::run(options, app);
    rt.block_on(engine.shutdown(&client));
    if let Err(err) = res {
        anyhow::bail!("Error en la interfaz gráfica (rust-glass): {err}");
    }
    Ok(())
}

fn main() {
    let is_smoke = std::env::args().any(|a| a == "--smoke-report");
    if !is_smoke {
        std::panic::set_hook(Box::new(|info| {
            report_fatal_error("Error inesperado en TUPAQ", &info.to_string());
        }));
    }

    if let Err(err) = run_app() {
        let msg = format!("{err:#}");
        if is_smoke {
            eprintln!("{msg}");
            std::process::exit(1);
        } else {
            report_fatal_error("Error al iniciar TUPAQ", &msg);
            std::process::exit(1);
        }
    }
}
