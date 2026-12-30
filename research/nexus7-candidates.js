/* Offline comparison only. Every call to predict() fits on strictly earlier exits. */
const N7Candidates=(()=>{
  "use strict";
  const logistic=z=>z<0?Math.exp(z)/(1+Math.exp(z)):1/(1+Math.exp(-z));
  const logit=p=>Math.log(Math.max(1e-8,p)/Math.max(1e-8,1-p));
  const validDate=x=>typeof x==="string"&&/^\d{4}-\d\d-\d\d$/.test(x)&&Number.isFinite(Date.parse(x))&&
    new Date(x).toISOString().slice(0,10)===x;
  function solve(a,b,n) {
    // Cholesky factorization of X'WX + I. The ridge includes the intercept.
    for(let i=0;i<n;i++){
      for(let j=0;j<=i;j++){
        let v=a[i*n+j];
        for(let k=0;k<j;k++)v-=a[i*n+k]*a[j*n+k];
        if(i===j&&!(v>0))throw Error("Invalid Hessian");
        a[i*n+j]=i===j?Math.sqrt(v):v/a[j*n+j];
      }
      for(let j=0;j<i;j++)b[i]-=a[i*n+j]*b[j];
      b[i]/=a[i*n+i];
    }
    for(let i=n-1;i>=0;i--){
      for(let j=i+1;j<n;j++)b[i]-=a[j*n+i]*b[j];
      b[i]/=a[i*n+i];
    }
    return b;
  }
  function fit(samples,features) {
    if(!samples.length)throw Error("Empty training sample");
    const width=features(samples[0].r).length,n=width+1;
    const avg=new Float64Array(width),den=new Float64Array(width),sd=new Float64Array(width);
    const inputs=samples.map(o=>features(o.r));
    for(let i=0;i<samples.length;i++)for(let j=0;j<width;j++){
      const v=inputs[i][j],w=samples[i].w;
      if(v===null)continue;
      if(!Number.isFinite(v))throw Error("Invalid covariate");
      den[j]+=w;avg[j]+=w*v;
    }
    for(let j=0;j<width;j++)avg[j]/=den[j]||1;
    for(let i=0;i<samples.length;i++)for(let j=0;j<width;j++){
      const v=inputs[i][j];
      if(v!==null)sd[j]+=samples[i].w*(v-avg[j])**2;
    }
    for(let j=0;j<width;j++)sd[j]=Math.sqrt(sd[j]/(den[j]||1));
    function scaled(a,out,k) {
      out[k]=1;
      for(let j=0;j<width;j++){
        const v=a[j];
        if(v!==null&&!Number.isFinite(v))throw Error("Invalid predictor");
        out[k+1+j]=v===null||sd[j]<1e-10?0:Math.max(-4,Math.min(4,(v-avg[j])/sd[j]));
      }
    }
    const X=new Float64Array(n*samples.length),beta=new Float64Array(n);
    for(let i=0;i<samples.length;i++)scaled(inputs[i],X,n*i);
    for(let iter=0;iter<30;iter++){
      const g=beta.slice(),H=new Float64Array(n*n);
      for(let a=0;a<n;a++)H[a*n+a]=1;
      for(let i=0;i<samples.length;i++){
        const k=n*i,s=samples[i];
        let z=0;
        for(let a=0;a<n;a++)z+=beta[a]*X[k+a];
        const p=logistic(z),err=(p-s.r.y)*s.w,v=p*(1-p)*s.w;
        for(let a=0;a<n;a++){
          const va=X[k+a];
          g[a]+=err*va;
          for(let b=0;b<=a;b++)H[a*n+b]+=v*va*X[k+b];
        }
      }
      const step=solve(H,g,n);
      for(let j=0;j<n;j++)beta[j]-=step[j];
      if(Math.max(...step.map(Math.abs))<1e-9){
        return {beta:[...beta],mean:[...avg],sd:[...sd],predict(r){
          const x=new Float64Array(n);
          scaled(features(r),x,0);
          return logistic(beta.reduce((s,b,i)=>s+b*x[i],0));
        }};
      }
    }
    throw Error("Unconverged ridge fit");
  }
  const models=["scaled","reversal","trend","sector"];
  function predict(history,current) {
    if(!current.length)throw Error("No forecast targets");
    const {date,h}=current[0];
    const compatible=r=>r.h===h&&Number.isFinite(r.p)&&r.p>=0&&r.p<=1&&
      Array.isArray(r.x)&&r.x.length===4&&r.x.every((v,j)=>Number.isFinite(v)||(j===3&&v===null));
    if(!validDate(date)||![5,10,21].includes(h)||!current.every(r=>r.date===date&&compatible(r)))
      throw Error("Bad forecast group");
    const samples=[],seen=new Set();let wins=0;
    for(const group of history) {
      if(!group.length)continue;
      const origin=group[0].date;
      if(!validDate(origin)||seen.has(origin))throw Error("Split or invalid date group");
      const syms=new Set();
      for(const r of group) {
        if(r.date!==origin||!validDate(r.exitDate)||r.exitDate<=origin||r.exitDate>=date||!compatible(r))
          throw Error("Immature, mixed or invalid training group");
        if(syms.has(r.symbol))throw Error("Duplicate training observation");
        syms.add(r.symbol);
        if(r.y!==null&&r.y!==0&&r.y!==1)throw Error("Invalid label");
      }
      const rows=group.filter(r=>r.y!==null);
      if(!rows.length)continue;
      seen.add(origin);
      for(const r of rows){samples.push({r,w:1/rows.length});wins+=r.y;}
    }
    const expanding=(wins+1)/(samples.length+2),fits={};
    if(seen.size>=12){
      fits.cal=fit(samples,r=>[logit(r.p)]);
      models.forEach((name,j)=>{fits[name]=fit(samples,r=>r.x.slice(0,j+1));});
    }
    const predictions=current.map(r=>{
      const p={half:.5,expanding,ticker:r.prior,...(h===10?{v1:r.old}:{}),n7:r.p};
      for(const name of ["cal",...models])p[name]=fits[name]?.predict(r)??expanding;
      if(Object.values(p).some(x=>!(x>=0&&x<=1)))throw Error("Invalid probability");
      return p;
    });
    return {predictions,dates:seen.size,n:samples.length,fits};
  }
  return Object.freeze({predict,fit,logistic});
})();
if(typeof module!=="undefined"&&module.exports)module.exports=N7Candidates;
