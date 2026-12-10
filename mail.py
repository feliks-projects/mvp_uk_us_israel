"""Inspect local email test messages; run from the project directory."""
import argparse
from app import connect, init, rows
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--to',help='Filter by recipient');p.add_argument('--limit',type=int,default=20); args=p.parse_args();init();c=connect()
q='SELECT * FROM outbox'+(' WHERE recipient=?' if args.to else '')+' ORDER BY id DESC LIMIT ?'
for r in rows(c,q,([args.to] if args.to else [])+[max(1,min(1000,args.limit))]):
 print(f"\n--- #{r['id']} | To: {r['recipient']} | {r['subject']} ---\n{r['body']}")
c.close()
