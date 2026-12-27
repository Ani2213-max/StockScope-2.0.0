"""Provider adapters + priority queue + backoff + circuit breaker + TTL cache + health.
No network by default: HttpProvider requires an injected opener (tests use fakes)."""
import heapq, itertools, time
class ProviderError(Exception):
    def __init__(self,msg,status=None): super().__init__(msg); self.status=status
class FakeProvider:
    name="fake"
    def __init__(self,data=None,failures=0,status=502):
        self.data=data or {}; self.failures=failures; self.status=status; self.calls=0
    def fetch(self,symbol):
        self.calls+=1
        if self.failures>0:
            self.failures-=1; raise ProviderError("fake failure",self.status)
        if symbol not in self.data: raise ProviderError("unknown symbol",404)
        return dict(self.data[symbol])
class HttpProvider:
    """Adapter shell only. opener(url)->dict must be injected; nothing is fetched implicitly."""
    def __init__(self,name,url_template,opener=None):
        self.name=name; self.url_template=url_template; self.opener=opener
    def fetch(self,symbol):
        if self.opener is None: raise ProviderError("no opener configured (offline by default)")
        return self.opener(self.url_template.format(symbol=symbol))
class CircuitBreaker:
    def __init__(self,fail_threshold=3,cooldown_s=600):
        self.fail_threshold=fail_threshold; self.cooldown_s=cooldown_s
        self.fails=0; self.open_until=0
    def allow(self,now): return now>=self.open_until
    def record(self,ok,now):
        if ok: self.fails=0; self.open_until=0
        else:
            self.fails+=1
            if self.fails>=self.fail_threshold: self.open_until=now+self.cooldown_s
    def state(self,now): return "open" if now<self.open_until else "closed"
class TTLCache:
    def __init__(self,ttl_s=300): self.ttl_s=ttl_s; self._d={}
    def get(self,key,now):
        hit=self._d.get(key)
        if hit and now-hit[0]<self.ttl_s: return hit[1]
        return None
    def put(self,key,value,now): self._d[key]=(now,value)
def backoff_delay(attempt,base_s=1.0,cap_s=60.0):
    """Deterministic exponential backoff (no jitter in tests; add jitter at call site if hosted)."""
    return min(cap_s,base_s*(2**attempt))
class PriorityQueue:
    """User lookups (priority 0) always drain before discovery scans (priority 1)."""
    def __init__(self): self._h=[]; self._n=itertools.count()
    def push(self,item,priority=1): heapq.heappush(self._h,(priority,next(self._n),item))
    def pop(self): return heapq.heappop(self._h)[2] if self._h else None
    def __len__(self): return len(self._h)
class ProviderPool:
    def __init__(self,providers,cache_ttl_s=300,clock=time.time):
        self.providers=list(providers); self.cache=TTLCache(cache_ttl_s); self.clock=clock
        self.breakers={p.name:CircuitBreaker() for p in self.providers}
        self.stats={p.name:{"ok":0,"err":0,"last_status":None} for p in self.providers}
    def fetch(self,symbol,use_cache=True):
        now=self.clock()
        if use_cache:
            hit=self.cache.get(symbol,now)
            if hit is not None: return {"data":hit,"source":"cache","stale":False}
        errors=[]
        for p in self.providers:
            if not self.breakers[p.name].allow(now):
                errors.append(f"{p.name}: circuit open"); continue
            try:
                data=p.fetch(symbol)
                self.breakers[p.name].record(True,now); self.stats[p.name]["ok"]+=1
                self.cache.put(symbol,data,now)
                return {"data":data,"source":p.name,"stale":False}
            except ProviderError as e:
                self.breakers[p.name].record(False,now); self.stats[p.name]["err"]+=1
                self.stats[p.name]["last_status"]=e.status
                errors.append(f"{p.name}: {e} (status {e.status})")
        # Fail closed: no data is an error, never neutral-filled.
        return {"data":None,"source":None,"stale":True,"error":"; ".join(errors) or "no providers"}
    def health(self):
        now=self.clock()
        return {name:{"circuit":self.breakers[name].state(now),**self.stats[name]}
                for name in self.stats}
