{
  description = "Solar-gas hot water controller: ESP32 firmware + MQTT plant simulator";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];

      # Prebuilt release binaries from github.com/espressif/esp-emulator.
      # Pinned by version + SRI hash so the devshell is reproducible.
      espEmuVersion = "1.5.0";
      espEmuRelayVersion = "2.0.0";

      espEmuAssets = {
        x86_64-linux = {
          triple = "x86_64-unknown-linux-gnu";
          hash = "sha256-aRPg3KCAI+0OKYSZoF7wVRj+7PyoxoEsqT69n+Wtuck=";
        };
        aarch64-linux = {
          triple = "aarch64-unknown-linux-gnu";
          hash = "sha256-2zVHzYJJY6UXo3LNZGtj5BghEBApNLWgIHKvV96c9I8=";
        };
      };

      espEmuRelayAssets = {
        x86_64-linux = {
          triple = "x86_64-unknown-linux-gnu";
          hash = "sha256-lG6kze03nXaUyBnkzIeSR/ULHjqH95OG7aKGGyh9zfI=";
        };
        aarch64-linux = {
          triple = "aarch64-unknown-linux-gnu";
          hash = "sha256-c5DgQY3pvdx0WT/q7U/xgSX+lbShnVRc8dt6Y+bjZV4=";
        };
      };
    in
    {
      devShells = nixpkgs.lib.genAttrs systems (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          emu = espEmuAssets.${system};
          relay = espEmuRelayAssets.${system};

          esp-emu = pkgs.stdenv.mkDerivation {
            pname = "esp-emu";
            version = espEmuVersion;
            src = pkgs.fetchurl {
              url = "https://github.com/espressif/esp-emulator/releases/download/v${espEmuVersion}/esp-emu-${espEmuVersion}-${emu.triple}.tar.gz";
              hash = emu.hash;
            };
            nativeBuildInputs = [ pkgs.autoPatchelfHook ];
            buildInputs = [ pkgs.stdenv.cc.cc.lib ];
            dontConfigure = true;
            dontBuild = true;
            installPhase = ''
              install -Dm755 esp-emu "$out/bin/esp-emu"
            '';
          };

          esp-emu-relay = pkgs.stdenv.mkDerivation {
            pname = "esp-emu-relay";
            version = espEmuRelayVersion;
            src = pkgs.fetchurl {
              url = "https://github.com/espressif/esp-emulator/releases/download/relay-v${espEmuRelayVersion}/esp-emu-relay-${espEmuRelayVersion}-${relay.triple}.tar.gz";
              hash = relay.hash;
            };
            nativeBuildInputs = [ pkgs.autoPatchelfHook ];
            buildInputs = [ pkgs.stdenv.cc.cc.lib ];
            dontConfigure = true;
            dontBuild = true;
            installPhase = ''
              install -Dm755 esp-emu-relay "$out/bin/esp-emu-relay"
            '';
          };
        in
        {
          default = pkgs.mkShell {
            packages = with pkgs; [
              platformio
              esptool
              mosquitto
              (python3.withPackages (
                ps: with ps; [
                  paho-mqtt
                  matplotlib
                  numpy
                ]
              ))
              gcc
              gnumake
              git
              curl
              tcpdump

              # mqtt-explorer     # GUI topic browser
              toxiproxy # loss/latency fault injection
              # mermaid-cli       # render docs/diagrams

              # docs/schematics/render.sh: Fritzing schematics, headless
              fritzing
              xvfb-run
              librsvg
              # docs/diagrams: flowcharts and block diagrams (D2)
              d2

              esp-emu
              esp-emu-relay
            ];

            NIX_LD = pkgs.lib.fileContents "${pkgs.stdenv.cc.bintools}/nix-support/dynamic-linker";
            NIX_LD_FLAGS = "-rpath ${
              pkgs.lib.makeLibraryPath [
                pkgs.stdenv.cc.cc.lib
                pkgs.glibc
              ]
            }";

            shellHook = ''
              export PLATFORMIO_CORE_DIR="$PWD/.cache/pio"
              echo "make test -> control logic | pio run -e nodea -> firmware | esp-emu runs it headless"
            '';
          };
        }
      );
    };
}
