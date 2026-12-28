# SPDX-License-Identifier: MIT OR Apache-2.0
cask "bloodcrate" do
  arch arm: "arm64"

  version "0.1.0"
  # Replace with the exact SHA-256 printed in SHA256SUMS.txt for the signed release DMG.
  sha256 "REPLACE_WITH_RELEASE_DMG_SHA256"

  url "https://github.com/bloodcrate/blood-crate/releases/download/v#{version}/BloodCrate-#{version}-#{arch}.dmg",
      verified: "github.com/bloodcrate/blood-crate/"
  name "BloodCrate"
  desc "Lightweight Linux VM runtime and Docker-compatible container engine"
  homepage "https://bloodcrate.com"

  depends_on arch: :arm64
  depends_on macos: ">= :ventura"

  app "BloodCrate.app"
  binary "#{appdir}/BloodCrate.app/Contents/MacOS/bcrate"
  binary "#{appdir}/BloodCrate.app/Contents/MacOS/bcr"

  uninstall quit: "com.bloodcrate.BloodCrate"

  zap trash: [
    "~/.bloodcrate",
    "~/.cache/bloodcrate",
    "~/Library/Caches/com.bloodcrate.BloodCrate",
    "~/Library/Preferences/com.bloodcrate.BloodCrate.plist",
  ]
end
