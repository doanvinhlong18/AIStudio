import type {Metadata} from 'next';
import './globals.css';
export const metadata:Metadata={title:'Mầm Studio · Hoạt hình từ ý tưởng',description:'Xưởng hoạt hình chibi cá nhân với thư viện nhân vật dùng lại.'};
export default function RootLayout({children}:{children:React.ReactNode}){
  return <html lang="vi"><body>{children}</body></html>;
}
