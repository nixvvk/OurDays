"""The two basics of every part that reads or writes the album's database: the time as it is stored, and a file that is
closed again."""
import contextlib,datetime,sqlite3
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def _writable_db(path):
 s=str(path)
 return bool(s and s!=':memory:' and 'mode=memory' not in s and 'mode=ro' not in s)
@contextlib.contextmanager
def _readonly_db(path,timeout=15):
 con=sqlite3.connect(path,timeout=timeout)
 try:yield con
 finally:con.close()
@contextlib.contextmanager
def opened(path,**options):
 """A database file that is committed and then closed at the end of the block. A plain `with sqlite3.connect(...)`
 commits but leaves the file open, and Windows will not move, replace or remove a file that is open."""
 options.setdefault('timeout',15)
 con=sqlite3.connect(path,**options)
 try:
  if _writable_db(path):
   con.execute('PRAGMA synchronous=NORMAL')
   con.execute(f"PRAGMA busy_timeout={max(1,int(options['timeout']*1000))}")
  with con:yield con
 finally:con.close()
