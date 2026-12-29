# SPDX-License-Identifier: MIT OR Apache-2.0
cask "bloodcrate" do
  arch arm: "arm64"

  version "0.1.0"
  # Replace with the exact SHA-256 printed in SHA256SUMS.txt for the signed release DMG.
  sha256 "REPLACE_WITH_RELEASE_DMG_SHA256"

  url "https://github.com/FernandoX7/blood-crate/releases/download/v#{version}/BloodCrate-#{version}-#{arch}.dmg",
      verified: "github.com/FernandoX7/blood-crate/"
  name "BloodCrate"
  desc "Lightweight Linux VM runtime and Docker-compatible container engine"
  homepage "https://bloodcrate.com/"

  livecheck do
    url "https://bloodcrate.com/updates/macos/appcast.xml"
    strategy :sparkle, &:short_version
  end

  auto_updates true
  depends_on arch: :arm64
  depends_on macos: :sequoia

  app "BloodCrate.app"
  binary "#{appdir}/BloodCrate.app/Contents/MacOS/bcrate"
  binary "#{appdir}/BloodCrate.app/Contents/MacOS/bcr"

  uninstall quit: "com.bloodcrate.BloodCrate"

  zap trash: [
    "~/.bloodcrate",
    "~/.cache/bloodcrate",
    "~/Library/Caches/com.bloodcrate.BloodCrate",
    "~/Library/HTTPStorages/com.bloodcrate.BloodCrate",
    "~/Library/Preferences/com.bloodcrate.BloodCrate.plist",
  ]
end
