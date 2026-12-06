import sys


if __name__ == "__main__":
    if "--classic" in sys.argv:
        from cyber_mission.app import run
    else:
        from cyber_mission.desktop import run

    run()
