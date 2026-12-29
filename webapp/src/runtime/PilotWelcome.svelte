<script lang="ts">
    import {tick} from 'svelte';
    export let proceed:()=>void;
    async function continueWelcome(){
        proceed();
        await tick();
        window.scrollTo({top:0,behavior:'instant'});
    }
</script>

<div class="panel stack pilot-welcome">
    <h2>Закрытое тестирование</h2>
    <div class="pilot-callout">
        <h3>Пожалуйста, прочитайте внимательно</h3>
        <p>Мы проверяем, удобно ли пользоваться Nutrium. <strong>Расскажите даже о мелочах</strong> — мелком тексте, неудобной кнопке или резкой анимации.</p>
    </div>
    <p>Нажмите <strong>«Обратная связь»</strong> вверху экрана. Достаточно пары слов. Если удобно, приложите скриншот.</p>
    <p>Сравнить варианты A, B, C и D можно в настройках в разделе «Оформление».</p>
    <p>Через неделю после настройки мы предложим пройти опрос. В нём около 30 вопросов, это займёт 15–20 минут.</p>
    <p>В статистике тестирования видны дни, когда вы открывали приложение, и дата последнего открытия. Содержимое дневника там не показывается.</p>
    <p>Спасибо за участие! Вы получите <strong>год бесплатного доступа</strong> с момента, когда обычная версия Nutrium станет доступна участникам тестирования.</p>
    <button class="primary" on:click={continueWelcome}>Продолжить</button>
</div>

<style>
    .pilot-welcome p {margin:0;line-height:1.5;}
    .pilot-welcome h2 {margin:0;}
    .pilot-callout {display:grid;gap:10px;padding:16px;background:var(--accent-light,#edf2dc);border-radius:12px;}
    .pilot-callout h3 {font-size:clamp(1.35rem,5vw,1.8rem);line-height:1.14;margin:0;font-weight:800;letter-spacing:-.025em;}
</style>
