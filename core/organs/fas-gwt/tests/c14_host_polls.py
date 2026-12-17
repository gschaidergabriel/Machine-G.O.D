import os, sys, tempfile, threading, json, urllib.request
from http.server import HTTPServer
d = tempfile.mkdtemp(); os.environ['MG_FASGWT_DB'] = d + '/w.sqlite'; os.environ['MG_FASGWT_ECA_DB'] = d + '/e.sqlite'
sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
import server
o = server.Organ(); srv = HTTPServer(('127.0.0.1', 0), server.make_handler(o)); threading.Thread(target=srv.serve_forever, daemon=True).start()
get = lambda p: json.load(urllib.request.urlopen('http://127.0.0.1:%d%s' % (srv.server_port, p)))
claim = lambda: {c['id']: c for c in get('/self')['claims']}['host_moment_polls']
c0 = claim(); assert c0['status'] == 'OBSERVED' and c0['value'] == 0, c0   # /self itself is not a moments poll
get('/moments'); get('/moments'); get('/self')  # (/status touches the workspace sqlite from another thread; the real server is single-threaded)
assert claim()['value'] == 2, 'polls of /moments must be counted, other routes not'
rep = {c['id']: c for c in get('/self')['claims']}; assert rep['host_reads_eca']['status'] == 'UNKNOWN', 'fetching is not the same as using'
srv.shutdown(); print('C14 organ observes host polls of /moments; host use stays UNKNOWN')
