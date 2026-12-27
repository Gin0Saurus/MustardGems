"""Everything the bot remembers: warnings, bans, levels, giveaways and OGs. One file, data.db."""
import sqlite3


class Database:
    def __init__(self, path):
        self.con = sqlite3.connect(path)
        self.con.executescript("""
            CREATE TABLE IF NOT EXISTS warnings(
                id INTEGER PRIMARY KEY AUTOINCREMENT, guild INT, user INT, staff INT,
                reason TEXT, at REAL);
            CREATE TABLE IF NOT EXISTS xp(
                guild INT, user INT, xp INT NOT NULL DEFAULT 0, last REAL NOT NULL DEFAULT 0,
                PRIMARY KEY(guild, user));
            CREATE TABLE IF NOT EXISTS giveaways(
                message INTEGER PRIMARY KEY, guild INT, channel INT, prize TEXT,
                winners INT, ends REAL, done INT NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS entries(
                message INT, user INT, PRIMARY KEY(message, user));
            CREATE TABLE IF NOT EXISTS bans(guild INT, user INT, staff INT, at REAL);
            CREATE TABLE IF NOT EXISTS ban_passes(guild INT, user INT, at REAL);
            CREATE TABLE IF NOT EXISTS newcomers(guild INT, user INT, PRIMARY KEY(guild, user));
            CREATE TABLE IF NOT EXISTS early(guild INT, user INT, PRIMARY KEY(guild, user));
        """)

    def run(self, sql, *args):
        with self.con:  # Saves straight away, or undoes it if it fails.
            return self.con.execute(sql, args)

    def all(self, sql, *args):
        return self.con.execute(sql, args).fetchall()

    def one(self, sql, *args):
        return self.con.execute(sql, args).fetchone()

    def close(self):
        self.con.close()
