import {defineConfig,loadEnv} from 'vite';
import {svelte} from '@sveltejs/vite-plugin-svelte';
export default defineConfig(({mode})=>({plugins:[svelte()],server:{proxy:{'/api':loadEnv(mode,'.','NUTRIUM_').NUTRIUM_API_ORIGIN||'http://127.0.0.1:8080'}}}));
