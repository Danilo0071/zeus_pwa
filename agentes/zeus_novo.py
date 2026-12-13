#!/usr/bin/env python3
"""
Zeus Agent - zeus_novo
Provides a simple command to display the current local time.
"""

import datetime
import sys

def mostrar_hora():
    """Print the current local time in ISO format."""
    agora = datetime.datetime.now()
    print(agora.isoformat(sep=' ', timespec='seconds'))

def main(args=None):
    """Entry point for the Zeus agent."""
    if args is None:
        args = sys.argv[1:]
    # No arguments expected; just show time.
    mostrar_hora()
    return 0

if __name__ == "__main__":
    sys.exit(main())
