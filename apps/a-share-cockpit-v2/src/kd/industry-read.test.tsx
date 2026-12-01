import {expect,it,vi} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
const calls=vi.hoisted(()=>vi.fn(()=>({loading:false,stale:false})));
vi.mock('./shared',async()=>({...await vi.importActual<typeof import('./shared')>('./shared'),useRead:calls}));
import {IndustryPanel} from './IndustryPanel';
import {read} from './model';

it('uses the native readonly membership contract rather than requiring an ok envelope',async()=>{
  renderToStaticMarkup(<IndustryPanel market={{components:[]}}/>);
  expect(calls).toHaveBeenCalledWith(null,0,true);
  const payload={readOnly:true,code:'881155.TI',state:'ok',asOf:null,rows:[{code:'sh600000',name:'浦发银行'}]};
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload),{status:200})));
  try{expect(await read('/api/cockpit/industry-members?code=881155.TI',true)).toEqual(payload);}
  finally{vi.unstubAllGlobals();}
});
