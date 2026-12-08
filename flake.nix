{
  description = "Goal Tracker GTK4 app in Python";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-utils,
    }:
    flake-utils.lib.eachDefaultSystem (
      system:
      let
        pkgs = import nixpkgs { inherit system; };
        python = pkgs.python3;
        appId = "io.github.YaroslavPanasiuk.GoalTracker";
      in
      {
        packages.default = python.pkgs.buildPythonApplication {
          pname = "goal-tracker";
          version = "0.2.0";
          pyproject = true;
          src = ./.;

          build-system = [ python.pkgs.setuptools ];

          dependencies = [ python.pkgs.pygobject3 ];

          nativeBuildInputs = [
            pkgs.wrapGAppsHook4
            pkgs.gobject-introspection
          ];

          buildInputs = [ pkgs.gtk4 ];

          # Tests run in checks.default; the gui tests need a display.
          doCheck = false;

          postInstall = ''
            install -Dm644 ${appId}.desktop $out/share/applications/${appId}.desktop
            for size in 16 24 32 64 128 256; do
              install -Dm644 icons/''${size}x''${size}.png \
                $out/share/icons/hicolor/''${size}x''${size}/apps/${appId}.png
            done
          '';

          meta = with pkgs.lib; {
            description = "GTK4 goal tracker with subtasks and deadlines";
            license = licenses.mit;
            platforms = platforms.linux;
            mainProgram = "goal-tracker";
          };
        };

        apps.default = {
          type = "app";
          program = "${self.packages.${system}.default}/bin/goal-tracker";
        };

        checks.default =
          pkgs.runCommand "goal-tracker-checks"
            {
              nativeBuildInputs = [
                (python.withPackages (ps: [
                  ps.pytest
                  ps.pygobject3
                ]))
                pkgs.ruff
                pkgs.gobject-introspection
              ];
              buildInputs = [ pkgs.gtk4 ];
              src = ./.;
            }
            ''
              cp -r $src source
              chmod -R u+w source
              cd source
              export HOME=$TMPDIR
              pytest -m "not gui" -p no:cacheprovider
              ruff check --no-cache goal_tracker tests
              touch $out
            '';

        formatter = pkgs.nixfmt-rfc-style;

        devShells.default = pkgs.mkShell {
          buildInputs = [
            python
            python.pkgs.pygobject3
            python.pkgs.pytest
            python.pkgs.setuptools
            pkgs.ruff
            pkgs.gtk4
            pkgs.gobject-introspection
            pkgs.gdk-pixbuf
            pkgs.pango
          ];
        };
      }
    );
}
