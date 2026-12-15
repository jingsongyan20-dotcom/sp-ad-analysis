/* Notes are keyed by model/date, independently of sorting and filtering. */
(function(root){
  const key=(model,date)=>JSON.stringify([model,date]);
  function validate(value){
    if(!value || value.version!==1 || !Array.isArray(value.notes))throw new Error('不是有效的日报备注文件（version=1、notes 列表）');
    const seen=new Set();
    return value.notes.map(r=>{
      if(!r || typeof r.model!=='string' || !r.model.trim() || typeof r.date!=='string' || !/^\d{4}-\d{2}-\d{2}$/.test(r.date) || !Number.isFinite(Date.parse(r.date)) || new Date(r.date).toISOString().slice(0,10)!==r.date || typeof r.text!=='string' || r.text.length>20000)throw new Error('备注中的型号、日期或文字格式无效（每条最多 20000 字）');
      const k=key(r.model,r.date);if(seen.has(k))throw new Error('备注文件存在重复的型号＋日期');seen.add(k);
      return {model:r.model,date:r.date,text:r.text};
    });
  }
  function merge(current,incoming,overwrite=false){
    const result=new Map(current.map(r=>[key(r.model,r.date),r]));let conflicts=0,changed=0;
    for(const r of incoming){const k=key(r.model,r.date),old=result.get(k);if(old && old.text!==r.text && !overwrite){conflicts++;continue;}if(!old||old.text!==r.text){result.set(k,r);changed++;}}
    return {notes:[...result.values()],conflicts,changed};
  }
  root.ReportNotes={key,validate,merge};if(typeof module!=='undefined')module.exports=root.ReportNotes;
})(typeof globalThis!=='undefined'?globalThis:this);
