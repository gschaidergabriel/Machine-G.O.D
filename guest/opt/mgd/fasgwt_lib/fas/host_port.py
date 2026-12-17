"""Host-neutral, pull-based integration seam. No outbound network or production DB writes."""
from .language import canonical, digest
import json

class HostPort:
    def __init__(self, workspace):
        self.workspace=workspace
        with workspace.db:
            workspace.db.execute('CREATE TABLE IF NOT EXISTS eea_delivery_ack (event_id TEXT PRIMARY KEY REFERENCES eea_events(id), payload BLOB NOT NULL)')
    def pending(self, limit=64):
        if type(limit) is not int or not 1<=limit<=256: raise ValueError('limit')
        rows=self.workspace.db.execute("SELECT e.id,e.payload FROM eea_events e LEFT JOIN eea_delivery_ack a ON e.id=a.event_id WHERE a.event_id IS NULL AND json_extract(e.payload,'$.kind') IN ('BROADCAST','SEMANTIC_BROADCAST','OVERLAY_BROADCAST') ORDER BY e.rowid LIMIT ?",(limit,))
        return [dict(json.loads(raw),event_id=eid) for eid,raw in rows]
    def ack(self,event_id,host_receipt_id):
        """Call only after trusted host has durably accepted the observation; not authentication."""
        if type(host_receipt_id) is not str or not 1<=len(host_receipt_id)<=128: raise ValueError('host receipt')
        db=self.workspace.db
        with db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT payload FROM eea_events WHERE id=?',(event_id,)).fetchone()
            if not row or json.loads(row[0])['kind'] not in ('BROADCAST','SEMANTIC_BROADCAST','OVERLAY_BROADCAST'): raise ValueError('not deliverable')
            payload={'event_id':event_id,'host_receipt_id':host_receipt_id,'authority':'none'}
            prev=db.execute('SELECT payload FROM eea_delivery_ack WHERE event_id=?',(event_id,)).fetchone()
            if prev and prev[0]!=canonical(payload): raise ValueError('conflicting ACK')
            db.execute('INSERT OR IGNORE INTO eea_delivery_ack VALUES(?,?)',(event_id,canonical(payload)))
            return digest(payload)
