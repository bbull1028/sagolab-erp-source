"""Create/reset an administrator from a private terminal."""
import argparse
import getpass
import sqlite3
import sys
from contextlib import closing
from app import create_app
from auth import set_user


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('username')
    parser.add_argument('--password-stdin', action='store_true')
    args = parser.parse_args()
    value = sys.stdin.readline().rstrip('\r\n') if args.password_stdin else getpass.getpass('Password (10+ characters): ')
    app = create_app()
    with closing(sqlite3.connect(app.config['DATABASE'])) as conn:
        set_user(conn, args.username, value)
    print('Single administrator account saved.')


if __name__ == '__main__':
    main()
