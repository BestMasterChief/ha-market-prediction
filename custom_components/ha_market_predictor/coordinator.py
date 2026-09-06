"""Coordinator for Market Prediction System."""
import asyncio, logging, math, time
from datetime import UTC,datetime,timedelta
from typing import Any
import yfinance as yf
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator,UpdateFailed
from .const import DOMAIN,MARKETS,CONF_UPDATE_INTERVAL,CONF_WEEKEND_ANALYSIS,CONF_CONFIDENCE_THRESHOLD,DEFAULT_UPDATE_INTERVAL,DEFAULT_WEEKEND_ANALYSIS,DEFAULT_CONFIDENCE_THRESHOLD,MAX_DATA_AGE_HOURS,MODEL_VERSION,PREDICTION_HORIZON
_LOGGER=logging.getLogger(__name__)
class MarketPredictionCoordinator(DataUpdateCoordinator[dict[str,Any]]):
    def __init__(self,hass,entry):
        options=entry.options
        self._weekend=options.get(CONF_WEEKEND_ANALYSIS,DEFAULT_WEEKEND_ANALYSIS)
        self._threshold=options.get(CONF_CONFIDENCE_THRESHOLD,DEFAULT_CONFIDENCE_THRESHOLD)
        interval=options.get(CONF_UPDATE_INTERVAL,entry.data.get(CONF_UPDATE_INTERVAL,DEFAULT_UPDATE_INTERVAL))
        self.processing=False
        self.device_info=DeviceInfo(identifiers={(DOMAIN,entry.entry_id)},name="Market Prediction System",manufacturer="BestMasterChief",model="Technical market outlook",sw_version="3.0.0")
        super().__init__(hass,_LOGGER,name=DOMAIN,update_interval=timedelta(hours=int(interval)))
    async def _async_update_data(self):
        if not self._weekend and datetime.now().weekday()>=5: return self._weekend_result()
        self.processing=True; start=time.perf_counter()
        result={"progress":0,"status":"Fetching market data","current_source":"Starting","processing_time":None,"last_updated":None,"last_error":None,"model_version":MODEL_VERSION,"prediction_horizon":PREDICTION_HORIZON}
        try:
            markets=list(MARKETS.items())
            values=await asyncio.gather(*(self._fetch_score(k,m) for k,m in markets),return_exceptions=True)
            errors=[]
            for index,((key,meta),value) in enumerate(zip(markets,values),1):
                result["progress"]=round(index/len(markets)*100); result["current_source"]=meta["name"]
                if isinstance(value,Exception):
                    msg=f"{meta['symbol']}: {value}"; errors.append(msg); result[key]=self._failed(meta,msg)
                else: result[key]=value
            result.update(status="Complete with warnings" if errors else "Complete",current_source="Analysis complete",last_error="; ".join(errors) if errors else None,processing_time=round((time.perf_counter()-start)/60,2),last_updated=datetime.now(UTC).isoformat())
            return result
        except Exception as err: raise UpdateFailed(f"Error updating market outlook: {err}") from err
        finally: self.processing=False
    def _weekend_result(self):
        return {"progress":100,"status":"Weekend analysis disabled","current_source":"Market closed","processing_time":None,"last_updated":datetime.now(UTC).isoformat(),"last_error":None,"model_version":MODEL_VERSION,"prediction_horizon":PREDICTION_HORIZON,**{k:self._failed(m,"Weekend analysis disabled") for k,m in MARKETS.items()}}
    async def _fetch_score(self,key,meta):
        error=None
        for attempt in range(3):
            try: return self._score(meta,await self.hass.async_add_executor_job(self._download,meta["symbol"]))
            except Exception as err:
                error=err
                if attempt<2: await asyncio.sleep(1.5*(attempt+1))
        raise RuntimeError(str(error))
    @staticmethod
    def _download(symbol):
        ticker=yf.Ticker(symbol); daily=ticker.history(period="3mo",interval="1d",auto_adjust=False); intraday=ticker.history(period="5d",interval="5m",auto_adjust=False)
        if daily is None or daily.empty: raise ValueError("No daily price history")
        daily=daily.dropna(subset=["Close"])
        if len(daily)<21: raise ValueError("Insufficient daily price history")
        closes=[float(v) for v in daily["Close"].tolist()]; volumes=[float(v) for v in daily["Volume"].tolist()] if "Volume" in daily else [0.0]*len(closes)
        price=closes[-1]; stamp=str(daily.index[-1]); granularity="daily"
        if intraday is not None and not intraday.empty:
            intraday=intraday.dropna(subset=["Close"])
            if not intraday.empty: price=float(intraday["Close"].iloc[-1]);stamp=str(intraday.index[-1]);granularity="intraday"
        return {"price":price,"previous":closes[-2],"closes":closes,"volumes":volumes,"high":float(daily["High"].iloc[-1]),"low":float(daily["Low"].iloc[-1]),"volume":volumes[-1],"timestamp":stamp,"granularity":granularity}
    def _score(self,meta,raw):
        c=raw["closes"];v=raw["volumes"]; price=raw["price"]; prev=raw["previous"]
        day=(price/prev-1)*100 if prev else 0; ma5=sum(c[-5:])/5;ma10=sum(c[-10:])/10;bias=(ma5/ma10-1)*100 if ma10 else 0;mom=(c[-1]/c[-6]-1)*100 if c[-6] else 0;rsi=self._rsi(c[-15:]);vol=self._volatility(c[-21:]);average=sum(v[-6:-1])/5 if len(v)>=6 else 0;vr=raw["volume"]/average if average else 1
        score=(0.4 if rsi<30 else -0.4 if rsi>70 else 0)+self._clip(mom,-3,3)*.35+self._clip(bias,-2,2)*.25+self._clip(day,-2.5,2.5)*.20+self._clip(vr-1,-.5,.5)*.20-min(vol,4)*.08
        score=self._clip(score,-4,4); direction="UP" if score>.2 else "DOWN" if score<-.2 else "FLAT"; confidence=int(self._clip(50+abs(score)*11-vol*4+min(abs(bias),2)*4,10,95)); signal="long" if direction=="UP" else "short" if direction=="DOWN" else "neutral"
        if confidence<self._threshold: signal="neutral"
        age=self._age(raw["timestamp"]); stale=age is None or age>MAX_DATA_AGE_HOURS
        return {"symbol":meta["symbol"],"market_name":meta["name"],"currency":meta["currency"],"prediction":f"{direction} {abs(score):.2f}%","direction":direction,"cfd_signal":signal,"expected_return_pct":round(score,3),"confidence":confidence,"latest_close":round(price,4),"prev_close":round(prev,4),"day_change_pct":round(day,3),"high":round(raw["high"],4),"low":round(raw["low"],4),"volume":round(raw["volume"],2),"data_granularity":raw["granularity"],"price_timestamp":raw["timestamp"],"data_age_hours":round(age,2) if age is not None else None,"stale":stale,"prediction_horizon":PREDICTION_HORIZON,"model_version":MODEL_VERSION,"score":round(score,3),"rsi_14":round(rsi,2),"ma5":round(ma5,4),"ma10":round(ma10,4),"ma_bias_pct":round(bias,3),"momentum_5d_pct":round(mom,3),"volatility_pct":round(vol,3),"volume_ratio":round(vr,3),"error":None}
    @staticmethod
    def _failed(meta,error): return {"symbol":meta["symbol"],"market_name":meta["name"],"currency":meta["currency"],"prediction":None,"direction":None,"cfd_signal":None,"expected_return_pct":None,"confidence":None,"latest_close":None,"prev_close":None,"day_change_pct":None,"high":None,"low":None,"volume":None,"data_granularity":None,"price_timestamp":None,"data_age_hours":None,"stale":True,"prediction_horizon":PREDICTION_HORIZON,"model_version":MODEL_VERSION,"error":error}
    @staticmethod
    def _clip(value,low,high): return max(low,min(high,value))
    @staticmethod
    def _rsi(prices):
        changes=[prices[i]-prices[i-1] for i in range(1,len(prices))];g=sum(max(x,0) for x in changes)/len(changes);l=sum(max(-x,0) for x in changes)/len(changes)
        return 100 if not l and g else 50 if not l else 100-100/(1+g/l)
    @staticmethod
    def _volatility(prices):
        r=[prices[i]/prices[i-1]-1 for i in range(1,len(prices)) if prices[i-1]]
        if len(r)<2:return 0
        mean=sum(r)/len(r);return math.sqrt(sum((x-mean)**2 for x in r)/len(r))*100
    @staticmethod
    def _age(stamp):
        try:
            dt=datetime.fromisoformat(stamp.replace("Z","+00:00"));dt=dt if dt.tzinfo else dt.replace(tzinfo=UTC);return (datetime.now(UTC)-dt).total_seconds()/3600
        except (TypeError,ValueError):return None
