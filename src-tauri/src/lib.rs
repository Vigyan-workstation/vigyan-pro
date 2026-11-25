use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

struct SidecarState(Mutex<Option<Child>>);

pub fn generate_session_token() -> String {
    let mut buf = [0u8; 32];
    let _ = getrandom::getrandom(&mut buf);
    buf.iter().map(|b| format!("{:02x}", b)).collect()
}

pub fn allocate_loopback_port(preferred: u16) -> u16 {
    if let Ok(listener) = TcpListener::bind(("127.0.0.1", preferred)) {
        if let Ok(addr) = listener.local_addr() {
            return addr.port();
        }
    }
    TcpListener::bind(("127.0.0.1", 0))
        .and_then(|l| l.local_addr())
        .map(|a| a.port())
        .unwrap_or(preferred)
}

fn find_sidecar_command(resource_dir: Option<PathBuf>) -> (PathBuf, Vec<String>) {
    let bin_name = if cfg!(windows) {
        "vigyan-bridge.exe"
    } else {
        "vigyan-bridge"
    };

    if let Some(res) = resource_dir {
        for cand in [
            res.join("resources").join("vigyan-bridge").join(bin_name),
            res.join("vigyan-bridge").join(bin_name),
        ] {
            if cand.is_file() {
                return (cand, vec![]);
            }
        }
    }

    // Dev fallback when running `cargo tauri dev` without PyInstaller bundle
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let sidecar_py = manifest_dir
        .parent()
        .unwrap_or(&manifest_dir)
        .join("src")
        .join("sidecar_main.py");
    let python_exe = if cfg!(windows) { "python" } else { "python3" };
    (PathBuf::from(python_exe), vec![sidecar_py.to_string_lossy().into_owned()])
}

fn wait_for_bridge_health(port: u16, child: &mut Child, timeout: Duration) -> bool {
    let deadline = Instant::now() + timeout;
    let addr = format!("127.0.0.1:{}", port);
    while Instant::now() < deadline {
        if let Ok(Some(_status)) = child.try_wait() {
            return false;
        }
        if let Ok(mut stream) = TcpStream::connect(&addr) {
            let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
            let req = format!(
                "GET /health HTTP/1.0\r\nHost: {}\r\nConnection: close\r\n\r\n",
                addr
            );
            if stream.write_all(req.as_bytes()).is_ok() {
                let mut resp = String::new();
                if stream.read_to_string(&mut resp).is_ok() && resp.contains("200 OK") {
                    return true;
                }
            }
        }
        std::thread::sleep(Duration::from_millis(120));
    }
    false
}

fn spawn_bridge_sidecar(app: &tauri::AppHandle, port: u16, token: &str) -> Option<Child> {
    let res_dir = app.path().resource_dir().ok();
    let (exe, mut args) = find_sidecar_command(res_dir);
    args.push("--port".to_string());
    args.push(port.to_string());

    let mut cmd = Command::new(&exe);
    cmd.args(&args)
        .env("VIGYAN_SESSION_TOKEN", token)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null());

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    match cmd.spawn() {
        Ok(mut child) => {
            wait_for_bridge_health(port, &mut child, Duration::from_secs(15));
            Some(child)
        }
        Err(_) => None,
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let port = allocate_loopback_port(8085);
    let token = generate_session_token();

    let app = tauri::Builder::default()
        .manage(SidecarState(Mutex::new(None)))
        .setup(move |app| {
            let child = spawn_bridge_sidecar(app.handle(), port, &token);
            if let Ok(mut guard) = app.state::<SidecarState>().0.lock() {
                *guard = child;
            }

            let init_js = format!(
                "window.VIGYAN_TOKEN = '{}'; window.AGENT_HOST = 'http://127.0.0.1:{}';",
                token, port
            );
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Vigyan Pro")
                .inner_size(1340.0, 780.0)
                .min_inner_size(960.0, 620.0)
                .initialization_script(&init_js)
                .build()?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Vigyan Pro Tauri application");

    app.run(|app_handle, event| {
        if let RunEvent::Exit = event {
            if let Ok(mut guard) = app_handle.state::<SidecarState>().0.lock() {
                if let Some(mut child) = guard.take() {
                    drop(child.stdin.take());
                    let _ = child.kill();
                    let _ = child.wait();
                }
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn session_token_is_64_hex_chars() {
        let t = generate_session_token();
        assert_eq!(t.len(), 64);
        assert!(t.chars().all(|c| c.is_ascii_hexdigit()));
    }

    #[test]
    fn allocate_port_returns_nonzero() {
        let p = allocate_loopback_port(0);
        assert!(p > 0);
    }
}
