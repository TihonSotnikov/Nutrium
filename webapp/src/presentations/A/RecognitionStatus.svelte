<script lang="ts">
    import { onMount } from 'svelte';

    export let correction = false;
    const recognitionMessages = [
        'Распознаём блюдо',
        'Оцениваем размер порции',
        'Уточняем калорийность',
        'Рассчитываем БЖУ',
        'Готовим карточку блюда',
    ];
    const correctionMessages = [
        'Уточняем блюдо',
        'Учитываем новые данные',
        'Пересчитываем пищевую ценность',
        'Проверяем изменения',
    ];
    let index = 0;
    let messages = recognitionMessages;
    $: {
        messages = correction ? correctionMessages : recognitionMessages;
        index = 0;
    }
    onMount(() => {
        const timer = window.setInterval(() => {
            index = (index + 1) % messages.length;
        }, 3000);
        return () => window.clearInterval(timer);
    });
</script>

<span role="status" aria-live="polite">{messages[index]}</span>
