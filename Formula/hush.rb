class Hush < Formula
  desc "Let AI agents use desktop apps in the background"
  homepage "https://hushdesktop.pages.dev/"
  version "0.9.0"
  license "MIT"

  on_macos do
    url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-macos.tar.gz"
    sha256 "14acf1100d9ef55eb8017bc5da8d39236cc19626582b443286e8a79ab8e96e0a"

    depends_on macos: :sequoia
  end

  on_linux do
    on_arm do
      url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-linux-aarch64.tar.gz"
      sha256 "f557719655001410142a55cec677da0076052ffbcd51d82a4ff3911796856748"
    end
    on_intel do
      url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-linux-x86_64.tar.gz"
      sha256 "75eaca658f8d44e8450d77457c7699d154726009b6095c9c42c5d3a0c6eb23bc"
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
