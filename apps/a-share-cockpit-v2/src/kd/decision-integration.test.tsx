import {beforeEach,expect,it,vi} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {MemoryRouter} from 'react-router';
import type {Market} from './model';

const seen=vi.hoisted(()=>({emotion:vi.fn(),industry:vi.fn()}));
vi.mock('./stock/EmotionPanel',()=>({EmotionPanel:(props:unknown)=>{seen.emotion(props);return null;}}));
vi.mock('./IndustryPanel',()=>({IndustryPanel:(props:unknown)=>{seen.industry(props);return null;}}));
import {Overview} from './market';
import {Review} from './review';

beforeEach(()=>{seen.emotion.mockClear();seen.industry.mockClear();});
it.each(['overview','review'])('%s passes the same dated market and refresh state to posture and sector detail',page=>{
  const market:Market={calendar:{session:'20261028'},components:[]};
  const onPick=vi.fn();
  renderToStaticMarkup(<MemoryRouter>{page==='overview'
    ? <Overview market={market} marketStale refresh={7} onPick={onPick}/>
    : <Review market={market} marketStale refresh={7} onPick={onPick}/>}</MemoryRouter>);
  expect(seen.emotion).toHaveBeenCalledWith(expect.objectContaining({market,marketStale:true,refresh:7,onSelectIndustry:expect.any(Function)}));
  expect(seen.industry).toHaveBeenCalledWith(expect.objectContaining({market,stale:true,refresh:7,onPick}));
  expect(seen.industry).toHaveBeenCalledTimes(1);
});
