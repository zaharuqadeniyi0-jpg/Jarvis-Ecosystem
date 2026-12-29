#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::Mutex;
use tauri::{Manager, RunEvent};
use tauri_plugin_shell::{process::{CommandChild, CommandEvent}, ShellExt};

struct BackendChild(Mutex<Option<CommandChild>>);

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .setup(|app| {
            let (mut events, child) = app.shell()
                .sidecar("jarvis-api")?
                .args(["--host", "127.0.0.1", "--port", "8765"])
                .spawn()?;
            app.manage(BackendChild(Mutex::new(Some(child))));
            tauri::async_runtime::spawn(async move {
                while let Some(event) = events.recv().await {
                    if let CommandEvent::Terminated(payload) = event {
                        eprintln!("JARVIS API sidecar exited: {:?}", payload);
                        break;
                    }
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building JARVIS Ecosystem desktop shell");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = handle.try_state::<BackendChild>() {
                if let Ok(mut child) = state.0.lock() {
                    if let Some(mut process) = child.take() {
                        let _ = process.kill();
                    }
                }
            }
        }
    });
}
