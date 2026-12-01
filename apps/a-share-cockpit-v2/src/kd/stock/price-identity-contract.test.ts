import { afterEach, describe, expect, it, vi } from 'vitest';
import { readResearch } from './readResearch';

const code = 'sh600584', clock = '2026-10-28T16:00:00+08:00';
function response() {
  return { ok:true, schemaVersion:1, code, state:'partial', verification:'single_origin', attempts:[],
    data:{ bars:[{date:'2026-10-27'}], stockIdentityVerified:true, identityEvidence:{ version:'active-stock-basic-exact-v1', checkedAt:clock,
      identity:{ code, tsCode:'600584.SH', name:'长电科技', exchange:'SSE', market:'主板', listDate:'2003-06-03', listStatus:'L', provider:'Tushare' } } },
    provenance:{ fetchedAt:clock, tradeDate:'2026-10-28' } };
}
async function read(body:unknown) {
  vi.setSystemTime(new Date('2026-10-28T17:00:00+08:00'));
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ok:true,status:200,json:async()=>body}));
  return readResearch(`/api/research?code=${code}&part=prices`);
}
afterEach(()=>{vi.unstubAllGlobals();vi.useRealTimers();});
describe('price master identity contract at browser boundary',()=>{
  it('accepts exact server-bound equity evidence, including partial auxiliary coverage',async()=>{
    const body=response();expect(await read(body)).toEqual(body);
  });
  it('rejects bare true instead of trusting an unbound boolean',async()=>{
    const body=response();delete (body.data as Partial<typeof body.data>).identityEvidence;
    await expect(read(body)).rejects.toThrow();
  });
  it.each(['code','exchange','future','unbound','listing','name','provider','index','conflict','malformedClock','listingAfterBars'])('rejects %s identity evidence',async kind=>{
    const body=response(),e=body.data.identityEvidence;
    if(kind==='code')e.identity.code='sh600519';
    if(kind==='exchange')e.identity.exchange='SZSE';
    if(kind==='future')e.checkedAt=body.provenance.fetchedAt='2026-10-29T16:00:00+08:00';
    if(kind==='unbound')e.checkedAt='2026-10-28T15:00:00+08:00';
    if(kind==='listing')e.identity.listDate='2026-10-29';
    if(kind==='name')e.identity.name='';
    if(kind==='provider')e.identity.provider='unknown';
    if(kind==='index')e.identity.listStatus='D';
    if(kind==='conflict')body.data.stockIdentityVerified=false;
    if(kind==='malformedClock')e.checkedAt=body.provenance.fetchedAt='2026-10-27T24:00:00+08:00';
    if(kind==='listingAfterBars')e.identity.listDate='2026-10-28';
    await expect(read(body)).rejects.toThrow();
  });
  it('keeps a false identity price response usable for explicitly unverified display',async()=>{
    const body=response();body.data.stockIdentityVerified=false;
    delete (body.data as Partial<typeof body.data>).identityEvidence;
    expect(await read(body)).toEqual(body);
  });
});
