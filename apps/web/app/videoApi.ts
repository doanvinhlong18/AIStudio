export async function videoApi<T>(path:string,method='GET',body?:unknown):Promise<T>{
  const response=await fetch(`/api/${path}`,{method,cache:'no-store',headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
  if(!response.ok){const error=await response.json().catch(()=>({detail:'Chưa kết nối được studio.'}));throw new Error(typeof error.detail==='string'?error.detail:'Kiểm tra lại thông tin đã nhập.');}
  return response.json();
}
