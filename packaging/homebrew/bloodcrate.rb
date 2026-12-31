# SPDX-License-Identifier: MIT OR Apache-2.0
cask "bloodcrate" do
  arch arm: "arm64"

  version "0.1.0"
  sha256 "7f5eb9f3793c4f5f209c5331955e9a57f5c3a5b0805871bd30fe4a55873288f5"

  url "https://github.com/FernandoX7/blood-crate/releases/download/v#{version}/BloodCrate-#{version}-#{arch}.dmg"
  name "Blood Crate"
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
