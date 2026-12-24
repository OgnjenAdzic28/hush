class Hush < Formula
  desc "Let AI agents use desktop apps in the background"
  homepage "https://hushdesktop.pages.dev/"
  version "0.9.1"
  license "MIT"

  on_macos do
    url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-macos.tar.gz"
    sha256 "b1d514fa7619e10cc23ab5cf029207d013665f2120417c3d7829e710223e3dfb"

    depends_on macos: :sequoia
  end

  on_linux do
    on_arm do
      url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-linux-aarch64.tar.gz"
      sha256 "f540772b3063156215f03de2db7218b173a88895b16aac7098bd0a49eca87d67"
    end
    on_intel do
      url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-linux-x86_64.tar.gz"
      sha256 "92330512f0b0612e36eede52d51a988cacfb5878e5989c04cd86f805a1084386"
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
