class Hush < Formula
  desc "Let AI agents use desktop apps in the background"
  homepage "https://hushdesktop.pages.dev/"
  version "0.10.0"
  license "MIT"

  on_macos do
    url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-macos.tar.gz"
    sha256 "64b1c098dde3dd27b9183996346a9c5be66c7570634149394a8a7e9dfaed8acc"

    depends_on macos: :sequoia
  end

  on_linux do
    on_arm do
      url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-linux-aarch64.tar.gz"
      sha256 "d783c6cddd5d07d2859407a4eba8804a9b56cd9f0d840b6795a133735329a8a4"
    end
    on_intel do
      url "https://github.com/OgnjenAdzic28/hush/releases/download/v#{version}/hush-linux-x86_64.tar.gz"
      sha256 "926e45e551b9852f78efbd7cbee6cf55eb85230e97bcf199c426db8e6b1ad805"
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
