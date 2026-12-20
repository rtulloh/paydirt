"""
Entry point for running the paydirt package as a module.
Usage: python -m paydirt [--play [-d easy|medium|hard] [--compact] | --load [file] | --auto away home | --web [--port PORT]]
"""

import logging
import os
import sys
import threading
import time
import webbrowser

from .packaging import get_all_season_paths, get_seasons_path

# Pre-import uvicorn for PyInstaller bundling
try:
    import uvicorn
except ImportError as e:
    print(f"Warning: uvicorn not available: {e}")


def get_web_static_path():
    """Get the path to web static files (works both in development and bundled)."""
    if getattr(sys, "frozen", False):
        # Running as bundled executable
        if hasattr(sys, "_MEIPASS"):
            # PyInstaller
            return os.path.join(sys._MEIPASS, "web_static")
        else:
            # cx_Freeze or similar
            return os.path.join(os.path.dirname(sys.executable), "web_static")
    else:
        # Running in development
        return os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "paydirt-web", "backend", "web_static"
        )


def start_web_server(port=8000, open_browser=True, user_data_dir=None):
    """Start the web server in a separate thread."""

    def run_server():
        global uvicorn
        try:
            import uvicorn
        except ImportError as e:
            print(f"Error: uvicorn not available: {e}")
            return

        # Import FastAPI
        from fastapi import FastAPI
        from fastapi.middleware.cors import CORSMiddleware
        from fastapi.responses import FileResponse

        # Create app
        app = FastAPI(title="Paydirt Web API", version="1.13.0")
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[f"http://127.0.0.1:{port}", f"http://localhost:{port}"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

        # Get paths
        web_static_path = get_web_static_path()

        # Try to load full backend routes
        try:
            # Both dev and bundled mode use the same path structure
            backend_path = os.path.join(
                sys._MEIPASS
                if getattr(sys, "frozen", False)
                else os.path.dirname(os.path.dirname(__file__)),
                "paydirt-web",
                "backend",
            )
            routes_file = os.path.join(backend_path, "routes.py")

            if os.path.exists(routes_file):
                # PyInstaller bundles files into directories, so routes.py might be
                # at routes.py/routes.py - check for that case
                actual_routes_file = routes_file
                if os.path.isdir(routes_file):
                    actual_routes_file = os.path.join(routes_file, "routes.py")

                # Add backend path to sys.path for routes.py's own imports
                if backend_path not in sys.path:
                    sys.path.insert(0, backend_path)
                # Also add the parent directories for paydirt imports
                paydirt_root = os.path.dirname(os.path.dirname(actual_routes_file))
                if paydirt_root not in sys.path:
                    sys.path.insert(0, paydirt_root)

                # Use importlib to load from file path directly
                import importlib.util

                spec = importlib.util.spec_from_file_location("routes", actual_routes_file)
                backend_routes = importlib.util.module_from_spec(spec)
                # Deferred annotations resolve through the owning module's namespace.
                previous_routes = sys.modules.get("routes")
                sys.modules["routes"] = backend_routes
                try:
                    spec.loader.exec_module(backend_routes)
                    native_directory = user_data_dir
                    if native_directory is None:
                        native_directory = os.environ.get("PAYDIRT_NATIVE_USER_DATA_DIR") or None
                    if native_directory is None and getattr(sys, "frozen", False):
                        from paydirt.packaging import get_user_data_path
                        native_directory = get_user_data_path()
                    if native_directory is not None:
                        from native_library_operations import (
                            configure_native_library,
                            install_native_library_guard,
                        )
                        configure_native_library(backend_routes, native_directory)
                        install_native_library_guard(app, backend_routes, f"http://127.0.0.1:{port}")
                    if not hasattr(backend_routes, "router"):
                        raise RuntimeError("routes.py has no router")
                    app.include_router(backend_routes.router)
                except Exception:
                    if previous_routes is None:
                        sys.modules.pop("routes", None)
                    else:
                        sys.modules["routes"] = previous_routes
                    raise
            else:
                raise FileNotFoundError(f"routes.py not found at {routes_file}")
        except Exception as e:
            logging.getLogger(__name__).exception("Could not load web API routes")
            raise RuntimeError("Could not load web API routes") from e

        # Health check
        @app.get("/api/health")
        async def health():
            return {"status": "ok"}

        # Root - serve index.html
        @app.get("/")
        async def root():
            index_path = os.path.join(web_static_path, "index.html")
            if os.path.isfile(index_path):
                return FileResponse(index_path)
            return {"error": "Web files not found"}

        # Static files - only serve specific static file patterns, NOT /api/* paths
        from fastapi.staticfiles import StaticFiles

        # Mount assets directory
        assets_path = os.path.join(web_static_path, "assets")
        if os.path.isdir(assets_path):
            app.mount("/assets", StaticFiles(directory=assets_path), name="assets")

        # Start uvicorn
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="info")
        server = uvicorn.Server(config)
        server.run()

    # Start server in a thread
    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()

    # Wait for server
    time.sleep(2)

    url = f"http://127.0.0.1:{port}"
    print(f"\nWeb UI: {url}\n")

    if open_browser:
        webbrowser.open(url)

    return server_thread


def main():
    """Main entry point - choose between interactive, chart-based, web, or simple mode."""
    # -w is the existing week option in interactive/automatic CLI games.
    cli_game = any(arg in sys.argv for arg in ("--play", "-p", "--auto", "-a", "auto"))
    web_requested = "--web" in sys.argv or ("-w" in sys.argv and not cli_game)
    # For bundled app: if no CLI args, start web mode; if CLI args present, run CLI
    if getattr(sys, "frozen", False):
        # Bundled app - check if CLI args are present
        cli_args = [
            "--play",
            "-p",
            "--auto",
            "-a",
            "--teams",
            "--simulate",
            "--scaffold-season",
            "-l",
            "--load",
            "--help",
            "-h",
        ]
        has_cli_arg = any(arg in sys.argv for arg in cli_args)

        if not has_cli_arg and not web_requested:
            # No CLI args - start web mode
            print("Starting Paydirt Web Interface...")
            start_web_server(port=8000, open_browser=True)
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                print("\nShutting down...")
            return
        # Has CLI args - fall through to CLI mode

    # Development mode - check CLI args
    if len(sys.argv) == 1 or web_requested:
        port = 8000
        open_browser = True

        # Parse --web options
        web_args = [a for a in sys.argv[1:] if a not in ["--web", "-w"]]
        for i, arg in enumerate(web_args):
            if arg == "--port" and i + 1 < len(web_args):
                try:
                    port = int(web_args[i + 1])
                except ValueError:
                    print(f"Error: --port requires a number, got '{web_args[i + 1]}'")
                    return
            elif arg == "--no-browser":
                open_browser = False

        start_web_server(port=port, open_browser=open_browser)

        # Keep the main thread alive
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nShutting down web server...")
        return

    # Check for --help or -h first
    if "--help" in sys.argv or "-h" in sys.argv:
        print("PAYDIRT - Football Board Game Simulation")
        print("=" * 50)
        print("\nUsage:")
        print("  python -m paydirt -p [options]               # Interactive game")
        print("  python -m paydirt -a <away> <home> [opts]  # CPU vs CPU simulation")
        print("  python -m paydirt --web [--port PORT]       # Web interface (browser)")
        print("  python -m paydirt --teams                   # List available teams")
        print("  python -m paydirt --simulate                # Run season simulation")
        print("  python -m paydirt --scaffold-season <year>  # Create season rules YAML")
        print("  python -m paydirt -l [file]                 # Resume saved game")
        print("\nPositional Arguments:")
        print("  away-team          Away team (e.g., 2026/Ironclads)")
        print("  home-team         Home team (e.g., 2026/Thunderhawks)")
        print("\nCommands:")
        print("  -p, --play        Interactive game")
        print("  -a, --auto        CPU vs CPU simulation")
        print("  --web             Web interface (browser)")
        print("  -l, --load        Resume saved game")
        print("  --teams           List available teams")
        print("  --simulate        Run season simulation")
        print("\nOptions:")
        print("  -d, --difficulty  CPU difficulty (easy|medium|hard)")
        print("  --coach-assist    Coach assist (off|hints|full|auto; default: auto)")
        print("  -c, --compact     Compact display")
        print("  -h, --help        Show this help message")
        print("  -H, --home <team>   Home team")
        print("  -A, --away <team>   Away team")
        print("  --playoff-game    Playoff game (no ties in OT)")
        print("  --web             Launch web interface")
        print("  --port <port>     Port for web server (default: 8000)")
        print("  --no-browser      Don't open browser automatically")
        print("  -w, --week        Week number for standings")
        print("  -r, --record      Record result to standings")
        print("  -y, --year        Season year for simulation (e.g., 2026)")
        print("\nNote: In interactive mode, the human player commands the first team listed.")
        print("\nExamples:")
        print("  python -m paydirt -p                   # menus to select teams")
        print("  python -m paydirt -p -H 2026/Ironclads -A 2026/Thunderhawks  # you are Ironclads")
        print(
            "  python -m paydirt -p -H 2026/Thunderhawks -A 2026/Ironclads  # you are Thunderhawks"
        )
        print("  python -m paydirt -a 2026/Ironclads 2026/Thunderhawks  # away @ home")
        print("  python -m paydirt -a 2026/Ironclads 2026/Thunderhawks --playoff-game")
        print("  python -m paydirt --scaffold-season 1995")
        return

    # Check for --scaffold-season
    if "--scaffold-season" in sys.argv:
        idx = sys.argv.index("--scaffold-season")
        force = "--force" in sys.argv
        if idx + 1 < len(sys.argv) and not sys.argv[idx + 1].startswith("-"):
            year_str = sys.argv[idx + 1]
            try:
                year = int(year_str)
            except ValueError:
                print(f"Error: --scaffold-season requires a year (integer), got '{year_str}'")
                return
            from .season_rules import scaffold_season_rules

            seasons_dir = get_seasons_path()
            season_dir = seasons_dir / str(year)
            yaml_path = season_dir / f"{year}.yaml"
            if yaml_path.exists() and not force:
                print(f"Error: {yaml_path} already exists. Use --force to overwrite.")
                return
            season_dir.mkdir(parents=True, exist_ok=True)
            yaml_content = scaffold_season_rules(year)
            yaml_path.write_text(yaml_content, encoding="utf-8")
            print(f"Created {yaml_path}")
            return
        else:
            print("Error: --scaffold-season requires a year argument")
            print("Usage: python -m paydirt --scaffold-season <year> [--force]")
            return

    if len(sys.argv) > 1 and sys.argv[1] in ["--load", "load"]:
        from .interactive_game import resume_game

        # Get optional save file path
        save_file = "paydirt_save.json"
        if len(sys.argv) > 2 and not sys.argv[2].startswith("-"):
            save_file = sys.argv[2]

        # Parse additional options
        difficulty = "medium"
        compact = False
        week = 0
        coach_assist = "auto"

        for i, arg in enumerate(sys.argv[2:], start=2):
            if arg in ["-d", "--difficulty"] and i + 1 < len(sys.argv):
                difficulty = sys.argv[i + 1]
            elif arg in ["--coach-assist"] and i + 1 < len(sys.argv):
                coach_assist = sys.argv[i + 1].lower()
                if coach_assist not in ["off", "hints", "full", "auto"]:
                    print(
                        f"Error: --coach-assist must be off, hints, full, or auto, "
                        f"got '{sys.argv[i + 1]}'"
                    )
                    return
            elif arg in ["--coach-assist"]:
                print("Error: --coach-assist requires a value (off, hints, full, or auto)")
                return
            elif arg in ["--compact", "-c"]:
                compact = True
            elif arg in ["--week", "-w"] and i + 1 < len(sys.argv):
                try:
                    week = int(sys.argv[i + 1])
                except ValueError:
                    pass

        resume_game(
            save_file=save_file,
            difficulty=difficulty,
            compact=compact,
            week=week,
            coach_assist=coach_assist,
        )
        return

    # Check for --auto/-a flag for CPU vs CPU mode
    if len(sys.argv) >= 2 and sys.argv[1] in ["--auto", "-a", "auto"]:
        # Check for --playoff-game flag
        is_playoff = "--playoff-game" in sys.argv or "--playoff" in sys.argv

        # Extract team specs (filter out flags)
        team_args = [arg for arg in sys.argv[2:] if not arg.startswith("-")]
        if len(team_args) >= 2:
            team1_name = team_args[0]
            team2_name = team_args[1]
            from .auto_game import run_auto_game

            run_auto_game(team1_name, team2_name, is_playoff=is_playoff)
            return
        else:
            print("Usage: python -m paydirt --auto <away> <home> [--playoff-game]")
            print("  or:   python -m paydirt -a <away> <home> [--playoff-game]")
            print("\nExamples:")
            print("  python -m paydirt --auto 2026/Ironclads 2026/Thunderhawks")
            print("  python -m paydirt --auto 2026/Ironclads 2026/Thunderhawks --playoff-game")
            return

    # Check for --play/-p flag for interactive mode
    if len(sys.argv) > 1 and sys.argv[1] in ["--play", "-p", "play"]:
        # Parse optional flags
        difficulty = "medium"  # default
        compact = False
        load_save = False
        save_file = None
        week = 0  # 0 means auto-assign
        home_team = None
        away_team = None
        human_is_home = True  # default to human at home
        is_playoff = False  # Track if this is a playoff game
        coach_assist = "auto"

        args = sys.argv[2:]
        i = 0
        # Check for --help first
        if "--help" in args:
            print(
                "Usage: python -m paydirt --play [-d easy|medium|hard] [--coach-assist off|hints|full|auto] [--compact] [--load [file]] [--week N] [--record] [--home team] [--away team] [--playoff-game]"
            )
            print("  Difficulty levels:")
            print("    easy   - CPU makes conservative decisions")
            print("    medium - Balanced CPU play calling (default)")
            print("    hard   - CPU makes aggressive, optimal decisions")
            print("  Display modes:")
            print("    --compact - Use compact display (less verbose)")
            print("  Coach assist (independent of difficulty):")
            print("    --coach-assist off|hints|full|auto")
            print("    auto - Easy: full; other difficulties: off (default)")
            print("    hints - Team identity and opponent scouting advice")
            print("    full  - Identity/scouting plus chart-only play suggestions")
            print("  Save/Load:")
            print("    --load [file] - Resume a saved game (default: paydirt_save.json)")
            print("  Standings:")
            print("    --week N   - Week number for recording to standings")
            print("    --record   - Prompt to record game to standings at end")
            print("  Teams:")
            print("    --home team - Your team (e.g., --home Chargers)")
            print("    --away team - Opponent team (e.g., --away Seahawks)")
            print("    Use team name or season/team (e.g., --home 1983/Chargers)")
            print("    Note: The human player commands --home team")
            print("  Playoff:")
            print("    --playoff-game - This is a playoff game (affects overtime rules)")
            return

        while i < len(args):
            if args[i] in ["-d", "--difficulty"]:
                if i + 1 < len(args):
                    difficulty = args[i + 1]
                    if difficulty not in ["easy", "medium", "hard"]:
                        print(
                            f"Error: -d/--difficulty must be easy, medium, or hard, got '{difficulty}'"
                        )
                        return
                    i += 2
                else:
                    print("Error: -d/--difficulty requires a value (easy, medium, or hard)")
                    return
            elif args[i] in ["--compact", "-c"]:
                compact = True
                i += 1
            elif args[i] in ["--coach-assist"]:
                if i + 1 < len(args):
                    coach_assist = args[i + 1].lower()
                    if coach_assist not in ["off", "hints", "full", "auto"]:
                        print(
                            f"Error: --coach-assist must be off, hints, full, or auto, "
                            f"got '{args[i + 1]}'"
                        )
                        return
                    i += 2
                else:
                    print("Error: --coach-assist requires a value (off, hints, full, or auto)")
                    return
            elif args[i] in ["--load", "-l"]:
                load_save = True
                # Check if next arg is a filename (not another flag)
                if i + 1 < len(args) and not args[i + 1].startswith("-"):
                    save_file = args[i + 1]
                    i += 2
                else:
                    i += 1
            elif args[i] in ["--week", "-w"]:
                if i + 1 < len(args):
                    try:
                        week = int(args[i + 1])
                        i += 2
                    except ValueError:
                        print(f"Error: --week requires a number, got '{args[i + 1]}'")
                        return
                else:
                    print("Error: --week requires a number")
                    return
            elif args[i] in ["--record", "-r"]:
                i += 1
            elif args[i] in ["--home", "-H"]:
                if i + 1 < len(args):
                    home_team = args[i + 1]
                    i += 2
                else:
                    print("Error: --home requires a team name")
                    return
            elif args[i] in ["--away", "-A"]:
                if i + 1 < len(args):
                    away_team = args[i + 1]
                    i += 2
                else:
                    print("Error: --away requires a team name")
                    return
            elif args[i] in ["--playoff-game", "--playoff"]:
                # This is a playoff game
                is_playoff = True
                i += 1
            else:
                i += 1

        # If user specified both --home and --away, determine position from order
        if home_team and away_team:
            # Find which flag came first in the original args
            away_idx = next((j for j, a in enumerate(args) if a == "--away"), 999)
            home_idx = next((j for j, a in enumerate(args) if a == "--home"), 999)
            if away_idx < home_idx:
                # --away came first: user plays that team (away), other is opponent (home)
                human_is_home = False
            else:
                # --home came first: user plays that team (home), other is opponent (away)
                human_is_home = True

        if load_save:
            from .interactive_game import resume_game

            save_file_arg = save_file if save_file else "paydirt_save.json"
            resume_game(
                save_file=save_file_arg,
                difficulty=difficulty,
                compact=compact,
                week=week,
                coach_assist=coach_assist,
            )
        else:
            from .interactive_game import run_interactive_game

            run_interactive_game(
                difficulty=difficulty,
                compact=compact,
                week=week,
                home_team=home_team,
                away_team=away_team,
                human_is_home=human_is_home,
                is_playoff=is_playoff,
                coach_assist=coach_assist,
            )
        return

    # Handle --teams flag
    if "--teams" in sys.argv:
        from .chart_loader import find_team_charts

        seasons_dir = str(get_seasons_path())
        charts = find_team_charts(seasons_dir)

        print("Available teams:")
        current_season = None
        for year, name, path in sorted(charts):
            if year != current_season:
                current_season = year
                print(f"\n{year}:")
            print(f"  {name}")
        return

    # Try chart-based mode first if team charts are available
    try:
        from .chart_loader import find_team_charts

        # Determine seasons directory using packaging helper
        seasons_dir = str(get_seasons_path())

        charts = find_team_charts(seasons_dir)

        if charts:
            # Show menu
            print("PAYDIRT - Football Simulation")
            print("-" * 40)
            print("  1. Play Interactive Game (Human vs CPU)")
            print("  2. Watch Simulation")
            print("  3. Exit")
            print()

            choice = input("Select option: ").strip()

            if choice == "1":
                # Ask for difficulty
                print("\nSelect CPU difficulty:")
                print("  [1] Easy   - CPU makes conservative decisions")
                print("  [2] Medium - Balanced CPU play calling (default)")
                print("  [3] Hard   - CPU makes aggressive, optimal decisions")
                print("  [Enter] = Medium")
                diff_choice = input("\nDifficulty: ").strip()
                difficulty = {"1": "easy", "2": "medium", "3": "hard"}.get(diff_choice, "medium")
                print("\nSelect coach assist (independent of difficulty):")
                print("  [1] Off")
                print("  [2] Hints - team identity and opponent scouting")
                print("  [3] Full  - hints plus chart-only play suggestions")
                print("  [Enter] = Auto (Easy: Full, otherwise Off)")
                assist_choice = input("\nCoach assist: ").strip()
                coach_assist = {"1": "off", "2": "hints", "3": "full"}.get(
                    assist_choice, "auto"
                )
                from .interactive_game import run_interactive_game

                run_interactive_game(difficulty=difficulty, coach_assist=coach_assist)
            elif choice == "2":
                from .cli_charts import main as charts_main

                charts_main()
            else:
                print("Goodbye!")
        else:
            # Fall back to simple CLI
            from .cli import main as simple_main

            simple_main()
    except ImportError as e:
        print(f"Import error: {e}")
        # Fall back to simple CLI
        from .cli import main as simple_main

        simple_main()


if __name__ == "__main__":
    main()
