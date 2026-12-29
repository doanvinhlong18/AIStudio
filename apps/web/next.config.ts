import type {NextConfig} from 'next';
const config:NextConfig={
  async rewrites(){return [{source:'/api/:path*',destination:'http://127.0.0.1:8000/api/:path*'}];},
  experimental:{proxyTimeout:180000,proxyClientMaxBodySize:'32mb'},
};
export default config;
