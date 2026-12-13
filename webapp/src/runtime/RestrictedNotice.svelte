<script lang="ts">
    export let dismiss:()=>void;
</script>

<div class="notice" role="status">
    Некоторые функции Nutrium могут быть вам недоступны. Вы можете продолжать пользоваться дневником.
    <button class="quiet" on:click={dismiss}>Понятно</button>
</div>
