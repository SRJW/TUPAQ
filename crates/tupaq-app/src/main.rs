#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

use anyhow::Result;
use std::sync::Arc;
use tracing_subscriber::EnvFilter;
use tupaq_audio::NativeAudioPlayer;
use tupaq_bridge::{BridgeClient, EngineProcess};
use tupaq_ui::TupaqGlassApp;

fn main() -> Result<()> {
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
        tracing::error!("UI exited with error: {err:?}");
    }
    Ok(())
}
