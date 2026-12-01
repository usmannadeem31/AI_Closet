"""Run from the repository root: python -m agents.run --text '...'"""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'web'))
from openai import OpenAI
from agents.core import Pipeline

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--text',required=True)
    parser.add_argument('--base-url',default='http://127.0.0.1:8000/v1')
    parser.add_argument('--model',default='ai-closet-local')
    parser.add_argument('--db',type=Path,default=ROOT/'data/wardrobe.sqlite3')
    parser.add_argument('--logs',type=Path,default=ROOT/'logs/agents')
    args=parser.parse_args()
    client=OpenAI(base_url=args.base_url,api_key='local',timeout=90,max_retries=0)
    result=Pipeline(client,args.model,args.db,log_dir=args.logs).run(args.text)
    print(json.dumps(result,indent=2))
    return 0 if result['status']=='ok' else 1
if __name__=='__main__':sys.exit(main())
