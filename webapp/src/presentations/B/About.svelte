<script lang="ts">
    import AboutContent from '../../runtime/AboutContent.svelte';
    export let personal=false;
    export let weight=true;
</script>

<article class="about-ledger">
    <AboutContent {personal} {weight}/>
</article>
