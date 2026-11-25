cask "vigyan-pro" do
  version "6.0.0"
  sha256 :no_check

  url "https://github.com/shreyansh001boy-tech/vigyan-pro-desktop/releases/download/v#{version}/Vigyan.Pro_#{version}_aarch64.dmg"
  name "Vigyan Pro"
  desc "Sovereign Air-Gapped STEM Workstation with SymPy CAS and Local AI"
  homepage "https://experimentlab.in"

  app "Vigyan Pro.app"

  postflight do
    system_command "/usr/bin/xattr",
                   args: ["-dr", "com.apple.quarantine", "#{appdir}/Vigyan Pro.app"],
                   sudo: false
  end

  zap trash: [
    "~/.vigyan/config.json",
    "~/Library/Application Support/in.experimentlab.vigyanpro",
  ]
end
