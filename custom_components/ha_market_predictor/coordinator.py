from __future__ import annotations
import asyncio,logging,time,math
from datetime import UTC,datetime,timedelta
import yfinance as yf
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator,UpdateFailed
from .const import DOMAIN,MARKETS,MODEL_VERSION,PREDICTION_HORIZON,CONF_UPDATE_INTERVAL,CONF_CONFIDENCE_THRESHOLD,DEFAULT_UPDATE_INTERVAL,DEFAULT_CONFIDENCE_THRESHOLD
_LOGGER=logging.getLogger(__name__)
class MarketPredictionCoordinator(DataUpdateCoordinator):
 def __init__(self,hass,entry):
  o=entry.options; self.threshold=o.get(CONF_CONFIDENCE_THRESHOLD,DEFAULT_CONFIDENCE_THRESHOLD); interval=o.get(CONF_UPDATE_INTERVAL,entry.data.get(CONF_UPDATE_INTERVAL,DEFAULT_UPDATE_INTERVAL)); self.processing=False; self.device_info=DeviceInfo(identifiers={(DOMAIN,entry.entry_id)},name="Market Prediction System",manufacturer="BestMasterChief",model="Technical outlook",sw_version="3.0.1"); super().__init__(hass,_LOGGER,name=DOMAIN,update_interval=timedelta(hours=int(interval)))
 async def _async_update_data(self):
  self.processing=True; start=time.perf_counter(); result={"progress":0,"status":"Fetching market data","current_source":"Starting","last_error":None,"model_version":MODEL_VERSION,"prediction_horizon":PREDICTION_HORIZON}
  try:
   items=list(MARKETS.items()); values=await asyncio.gather(*(self._fetch(k,m) for k,m in items),return_exceptions=True); errors=[]
   for i,((k,m),v) in enumerate(zip(items,values,strict=True),1):
    result["progress"]=round(i/len(items)*100); result["current_source"]=m["name"]
    if isinstance(v,Exception): errors.append(str(v)); result[k]=self._failed(m,str(v))
    else: result[k]=v
   result.update(status="Complete with warnings" if errors else "Complete",current_source="Analysis complete",last_error="; ".join(errors) if errors else None,processing_time=round((time.perf_counter()-start)/60,2),last_updated=datetime.now(UTC).isoformat()); return result
  except Exception as err: raise UpdateFailed(str(err)) from err
  finally:self.processing=False
 async def _fetch(self,key,meta):
  err=None
  for attempt in range(3):
   try:return self._score(meta,await self.hass.async_add_executor_job(self._download,meta["symbol"]))
   except Exception as e:
    err=e
    if attempt<2:await asyncio.sleep(1.5*(attempt+1))
  raise RuntimeError(str(err))
 @staticmethod
 def _download(symbol):
  t=yf.Ticker(symbol); d=t.history(period="3mo",interval="1d",auto_adjust=False); intr=t.history(period="5d",interval="5m",auto_adjust=False)
  if d is None or d.empty or len(d)<21:raise ValueError("Insufficient price history")
  d=d.dropna(subset=["Close"]); c=[float(x) for x in d["Close"].tolist()]; v=[float(x) for x in d["Volume"].tolist()] if "Volume" in d else [0.0]*len(c); price=c[-1];stamp=str(d.index[-1]);gran="daily"
  if intr is not None and not intr.empty:
   intr=intr.dropna(subset=["Close"]);
   if not intr.empty:price=float(intr["Close"].iloc[-1]);stamp=str(intr.index[-1]);gran="intraday"
  return {"price":price,"previous":c[-2],"closes":c,"volumes":v,"high":float(d["High"].iloc[-1]),"low":float(d["Low"].iloc[-1]),"volume":v[-1],"timestamp":stamp,"granularity":gran}
 def _score(self,m,r):
  c=r["closes"];v=r["volumes"];day=(r["price"]/r["previous"]-1)*100;ma5=sum(c[-5:])/5;ma10=sum(c[-10:])/10;bias=(ma5/ma10-1)*100;mom=(c[-1]/c[-6]-1)*100;score=max(-4,min(4,mom*.35+max(-2,min(2,bias))*.25+max(-2.5,min(2.5,day))*.2)); direction="UP" if score>.2 else "DOWN" if score<-.2 else "FLAT";confidence=int(max(10,min(95,50+abs(score)*11)));signal="long" if direction=="UP" and confidence>=self.threshold else "short" if direction=="DOWN" and confidence>=self.threshold else "neutral";return {"symbol":m["symbol"],"market_name":m["name"],"currency":m["currency"],"prediction":f"{direction} {abs(score):.2f}%","direction":direction,"cfd_signal":signal,"expected_return_pct":round(score,3),"confidence":confidence,"latest_close":round(r["price"],4),"prev_close":round(r["previous"],4),"day_change_pct":round(day,3),"high":round(r["high"],4),"low":round(r["low"],4),"volume":round(r["volume"],2),"data_granularity":r["granularity"],"price_timestamp":r["timestamp"],"stale":True,"model_version":MODEL_VERSION,"prediction_horizon":PREDICTION_HORIZON,"error":None}
 @staticmethod
 def _failed(m,e):return {"symbol":m["symbol"],"market_name":m["name"],"prediction":None,"direction":None,"cfd_signal":None,"expected_return_pct":None,"confidence":None,"stale":True,"error":e}
