<script lang="ts">
 import type {RendererRuntime} from './contract';
 import {surveyStarted} from './weekly-survey';
 export let runtime:RendererRuntime;
 const {surveyAnswers,busy}=runtime.state;
 const {navigate}=runtime.actions;
</script>
<div class="panel stack" data-weekly-survey-banner>
 <h2>Помогите улучшить Nutrium</h2>
 <p>Вы уже неделю тестируете Nutrium. Поделитесь своим опытом — это поможет нам улучшить приложение.</p>
 <strong>Около 30 вопросов · 15–20 минут</strong>
 <small>Ответы сохраняются автоматически. Вы можете продолжить позже.</small>
 <button class="primary" disabled={$busy} on:click={()=>navigate('survey')}>{surveyStarted($surveyAnswers)?'Продолжить опрос':'Пройти опрос'}</button>
</div>
