import {mount,tick} from 'svelte';
import Runtime from './runtime/Runtime.svelte';
import './platform/viewport.css';
document.documentElement.dataset.nutriumRenderer='neutral';
mount(Runtime,{target:document.getElementById('app')!});
void tick().then(()=>document.getElementById('startup-shell')?.remove());
