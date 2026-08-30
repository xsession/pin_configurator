from __future__ import annotations
import json, pathlib, subprocess, sys, time
ROOT=pathlib.Path(__file__).resolve().parents[1]
VM=ROOT/'.uploads'/'vendor_matrix'

def one(kind,path):
    code = r'''
import json, sys
kind,path=sys.argv[1:]
if kind=='mcu':
 from src.pdf_parser import parse_datasheet
 i=parse_datasheet(path)
 print(json.dumps({'vendor':i.device.vendor,'part':i.device.soc,'packages':len(i.packages),'mux_pins':len(i.pin_mux),'mux_entries':sum(len(x) for x in i.pin_mux.values()),'flash_kb':i.device.flash_size_kb,'sram_kb':i.device.sram_size_kb,'clock_hz':i.device.clock_hz}))
else:
 from src.sensor_parser import parse_sensor_datasheet
 i=parse_sensor_datasheet(path)
 print(json.dumps({'vendor':i.summary.vendor,'part':i.summary.part_number,'protocol':i.address.protocol,'addresses':[hex(x) for x in i.address.i2c_addresses],'registers':len(i.register_map.registers)}))
'''
    t=time.monotonic()
    try:
      r=subprocess.run([sys.executable,'-c',code,kind,str(path)],cwd=ROOT,capture_output=True,text=True,timeout=90)
      elapsed=time.monotonic()-t
      if r.returncode:
        return {'file':path.name,'kind':kind,'ok':False,'elapsed_s':round(elapsed,2),'error':(r.stderr or r.stdout)[-1000:]}
      lines=[x for x in r.stdout.splitlines() if x.strip()]
      data=json.loads(lines[-1]); data.update(file=path.name,kind=kind,ok=True,elapsed_s=round(elapsed,2)); return data
    except subprocess.TimeoutExpired:
      return {'file':path.name,'kind':kind,'ok':False,'elapsed_s':90,'error':'timeout'}
    except Exception as e:
      return {'file':path.name,'kind':kind,'ok':False,'elapsed_s':round(time.monotonic()-t,2),'error':repr(e)}

out=[]
for p in sorted(VM.glob('mcu_*.pdf')): out.append(one('mcu',p)); print(json.dumps(out[-1]),flush=True)
for p in sorted(VM.glob('sensor_*.pdf')): out.append(one('sensor',p)); print(json.dumps(out[-1]),flush=True)
summary={'total':len(out),'ok':sum(x['ok'] for x in out),'failed':sum(not x['ok'] for x in out),'mcu_ok':sum(x['ok'] and x['kind']=='mcu' for x in out),'sensor_ok':sum(x['ok'] and x['kind']=='sensor' for x in out)}
report={'summary':summary,'results':out}
(ROOT/'review_artifacts'/'parser-matrix.json').write_text(json.dumps(report,indent=2)+'\n')
print('SUMMARY',json.dumps(summary))
