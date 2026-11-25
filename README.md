# Vigyan Pro Workstation (v6.0.0)

[![ExperimentLab](https://img.shields.io/badge/Developed%20By-ExperimentLab.in-000000.svg)](https://experimentlab.in)
[![License - PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial-000000.svg)](LICENSE)
[![Security - Air-Gapped Zero Egress](https://img.shields.io/badge/Security-Air--Gapped%20Zero--Egress-000000.svg)](SECURITY.md)
[![Architecture - Pure STEM](https://img.shields.io/badge/Architecture-Deterministic%20SymPy%20CAS-000000.svg)](#system-architecture)
[![Roadmap](https://img.shields.io/badge/Roadmap-View%20Milestones-000000.svg)](ROADMAP.md)
[![Issues](https://img.shields.io/badge/Issues-Report%20Bug-000000.svg)](https://github.com/shreyansh001boy-tech/vigyan-pro-desktop/issues)

> **Sovereign, Air-Gapped Physical Engineering & Scientific Intelligence Desktop Workstation**  
> *Developed by [ExperimentLab.in](https://experimentlab.in). 100% On-Device. Zero Cloud Telemetry.*  
> *"Your AI Never Leaves the Room." Local mathematical derivations, exact SymPy + Pint Computer Algebra System, and native multi-OS desktop software.*

---

## 1. System Architecture

```
┌────────────────────────────────────────────────────────────────────────┐
│  Vigyan Pro Desktop Shell (WebKitGTK Linux / WebView2 Win / Mac WKWeb) │
│  • Obsidian Pitch-Black & Academic Paper Light Themes                  │
│  • Zero-Node Client Runtime: Pre-compiled Svelte 5 bundle (src/dist/)  │
│  • Receipts Archive (⌘2), On-Demand Receipt Inspector & Overleaf Studio│
│  • Ephemeral Session Security Token & Localhost Strict CORS Boundary   │
├────────────────────────────────────────────────────────────────────────┤
│  STEM Derivations & Verified Mathematical Reasoning                    │
│  • Exact Computer Algebra System (SymPy CAS) + Pint Dimensional Check  │
│  • Deterministic Calculus, ODEs, Matrix Algebra & Physics Constants    │
│  • Sandboxed 2D Function Plotter (no eval / no unsafe-eval)            │
│  • Markdown, KaTeX, Cryptographic .rcpt.json & 1-Click PDF Export      │
├────────────────────────────────────────────────────────────────────────┤
│  4-Bit Sovereign Engine Fleet (src/launch_desktop.py + llama-server)   │
│  • Gemma 4 E2B (4-bit QAT, 3.35 GB) — Ultra-Fast 8 GB Laptop Tier     │
│  • Gemma 4 E4B (4-bit QAT, 5.15 GB) — Daily Multimodal Reasoning       │
│  • Vigyan Gen 4 7B (4-bit, 4.47 GB) — Doctoral Proofs & STEM CAS       │
│  • Multi-Hardware Acceleration: Metal (macOS), CUDA, Vulkan & CPU AVX2 │
├────────────────────────────────────────────────────────────────────────┤
│  Desktop-Only Multi-OS Distribution                                    │
│  • Desktop GUI: Linux (.deb, .tar.gz), macOS Universal, Windows (.zip) │
│  • Cryptographic Release Verification (SHA256SUMS) & Receipt Audits    │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Security & Air-Gap Standard

Vigyan Pro Workstation is architected for strict data sovereignty and research privacy:

* **Zero Background Telemetry:** Local inference and CAS derivations run 100% offline. Zero analytics, session tracking, or remote font CDNs. Outbound network access is strictly confined to user-initiated Hugging Face model downloads.
* **Strict Content Security Policy (CSP):**
  ```http
  default-src 'self' 'unsafe-inline' data: blob: http://127.0.0.1:* http://localhost:*;
  object-src 'none'; frame-src 'none'; base-uri 'self'; form-action 'none';
  ```
* **Input/Output Sanitization:** All queries, streaming outputs, receipt AST verification, and inline formula plots run without `eval()` or `'unsafe-eval'`, neutralizing DOM injection and Cross-Site Scripting (XSS).
* **Restricted Navigation Handlers:** Native desktop webviews intercept all navigation requests (`decide-policy`). Arbitrary external URLs cannot be opened inside the application window.
* **Headless Receipt Verification:** Verify any external `.rcpt.json` file by dropping it onto the **Receipts Archive** (`⌘2`) or running `python3 src/derivation_receipt.py <receipt.rcpt.json>`.

For complete threat models and reporting procedures, read [SECURITY.md](SECURITY.md).

---

## 3. Supported Platforms & System Requirements

| OS | Engine | Hardware Backends | Recommended |
| :--- | :--- | :--- | :--- |
| **Linux (x86_64)** | WebKitGTK 4.1 (`gir1.2-webkit2-4.1`) | NVIDIA CUDA, AMD/Intel Vulkan, CPU AVX2 | 8–16 GB RAM, 4 cores |
| **Windows** | Microsoft Edge WebView2 | NVIDIA CUDA, Vulkan, CPU AVX2 | 8–16 GB RAM, 4 cores |
| **macOS** | Apple Cocoa WKWebView | Apple Metal (M1–M4), Intel CPU | 8–16 GB Unified Memory |

---

## 4. Multi-OS Packaging & Installation (v6.0.0)

Build distributable bundles directly with `./package.sh 6.0.0` or download release artifacts from `shreyansh001boy-tech/vigyan-pro-desktop`:

### Linux (Debian / Ubuntu / Mint / Pop!_OS)
```bash
sha256sum --check --ignore-missing SHA256SUMS
sudo apt install ./vigyan-pro_6.0.0_amd64.deb
vigyan-pro
```

### Linux Portable (Arch, Fedora, openSUSE, RHEL)
```bash
tar -xzf vigyan-pro_6.0.0_linux_x86_64.tar.gz
cd vigyan-pro-6.0.0
./vigyan-pro
```

### macOS (Apple Silicon M1–M4 & Intel Universal)
```bash
tar -xzf vigyan-pro_6.0.0_macos_universal.tar.gz
cd vigyan-pro-6.0.0
./Vigyan-Pro.command
```

### Windows 10 / 11 (64-bit)
1. Extract `vigyan-pro_6.0.0_windows_x86_64.zip`.
2. Double-click `Vigyan-Pro.bat` or run the Inno Setup installer.

---

## 5. Clean Uninstallation

All model files are stored separately from the app binary. Removing the app does **not** delete downloaded models; follow the per-OS steps below to remove everything cleanly.

### Linux — `.deb` Package
```bash
# Remove the app (Tauri .deb registered package)
sudo apt remove --purge vigyan-pro

# Remove models and app data (optional — frees 3–15 GB)
rm -rf ~/.local/share/in.experimentlab.vigyanpro

# Remove any dev-install leftovers
rm -rf ~/.local/share/vigyan-pro-tauri
rm -f  ~/.local/bin/vigyan-pro
```

### Linux — AppImage (portable)
```bash
# Delete the AppImage binary
rm -f ~/Downloads/vigyan-pro_6.0.0_amd64.AppImage

# Remove models and app data (optional)
rm -rf ~/.local/share/in.experimentlab.vigyanpro
```

### macOS — `.dmg` Installer
```bash
# 1. Drag "Vigyan Pro.app" from /Applications to Trash, or:
sudo rm -rf "/Applications/Vigyan Pro.app"

# 2. Remove models and app support data (optional — frees 3–15 GB)
rm -rf ~/Library/Application\ Support/in.experimentlab.vigyanpro
```

### Windows 10 / 11 — `.msi` / NSIS Installer
```
1. Open Settings → Apps → Installed Apps
2. Search "Vigyan Pro" → click Uninstall
   (or via Control Panel → Programs → Uninstall a program)

3. To remove model files (optional — frees 3–15 GB):
   - Open File Explorer → %APPDATA%\in.experimentlab.vigyanpro
   - Delete the entire folder
```

> **Note**: Model weights (`.gguf` files) are never bundled with the installer — they are downloaded on first use by the Model Vault. Removing the app leaves models on disk so you can reinstall later and resume without re-downloading. Delete the data folder above only if you want to reclaim disk space.

---

## 6. Intellectual Property & Legal Notice

Copyright © 2026 ExperimentLab.in (https://experimentlab.in). All rights reserved.

### Non-Commercial License
This software is licensed under the **PolyForm Noncommercial License 1.0.0**.
- **Permitted**: Academic research, educational study, personal engineering evaluation.
- **Prohibited**: Commercial exploitation, fee-based hosted APIs, proprietary redistribution, and SaaS deployment without a commercial license.

For commercial licensing and enterprise fleet inquiries:
- **Web**: [experimentlab.in](https://experimentlab.in)
- **Email**: [support@experimentlab.in](mailto:support@experimentlab.in)
