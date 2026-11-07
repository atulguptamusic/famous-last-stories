"""Project-local US check using IPinfo while Cloudflare trace times out.
Retains the shared launcher's dual-transport/TLS/no-bypass behavior and the
same already-configured proxy. Never changes global routing or credentials.
"""
from pathlib import Path
import importlib.util,ipaddress,json
path=Path(__file__).resolve().parents[2]/'upload-network/us_proxy.py'
spec=importlib.util.spec_from_file_location('shared_us_route',path)
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
base.TRACE_URL='https://ipinfo.io/json'
EXPECTED_IP='45.56.143.125'
def parse_location(body):
 try:
  data=json.loads(body)
  if not isinstance(data,dict) or data.get('country')!='US':raise ValueError('country')
  address=ipaddress.ip_address(data.get('ip',''))
  if not address.is_global or str(address)!=EXPECTED_IP:raise ValueError('exit')
 except (ValueError,TypeError):
  raise base.RoutingError('Expected US exit was not independently verified; no publisher was started.') from None
 return str(address)
base.parse_trace=parse_location
original_check=base.check_exit
def check_exit(proxy):
 result=original_check(proxy)
 result['location_service']='https://ipinfo.io/json'
 result['expected_ip_matched']=result['ip']==EXPECTED_IP
 return result
base.check_exit=check_exit
if __name__=='__main__':raise SystemExit(base.main())
