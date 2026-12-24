class Hush < Formula
  desc "Let AI agents use desktop apps in the background"
  homepage "https://hushdesktop.pages.dev/"
  version "0.9.2"
  license "MIT"

  on_macos do
    url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-macos.tar.gz"
    sha256 "75713055fef51efb07b98937343f9c4d728c4ee934fff2a5e5dce415ad238bb8"

    depends_on macos: :sequoia
  end

  on_linux do
    on_arm do
      url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-linux-aarch64.tar.gz"
      sha256 "fa6d974da0bcabe9d1c1e178156f6003a051b3133fee778d39d8c58bb0ab07e9"
    end
    on_intel do
      url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-linux-x86_64.tar.gz"
      sha256 "c746f7fd067e80d1616a352c0c15c924572c8f0c62665a0c45ca5ec86fe9489d"
    end
  end

  def install
    bin.install "hush"
  end

  def caveats
    <<~EOS
      Run `hush setup` to check permissions and install the agent skills.
      To use only the MCP server, configure your client to run #{opt_bin}/hush mcp.
    EOS
  end

  test do
    assert_equal "hush #{version}", shell_output("#{bin}/hush --version").strip
  end
end
