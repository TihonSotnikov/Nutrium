import Renderer from './Renderer.svelte';
import {neutralMotion} from '../../motion/foundation';
import type {RendererDefinition} from '../../runtime/appearance';
export default {component:Renderer,motion:neutralMotion,chrome:{header:'#ffffff',background:'#ffffff',bottomBar:'#ffffff'}} satisfies RendererDefinition;
