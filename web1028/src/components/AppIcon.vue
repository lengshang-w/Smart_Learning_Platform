<script setup>
defineProps({ name: { type: String, default: 'book' }, size: { type: [Number, String], default: 20 } })
const paths = {
 home: 'M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1Z',
 book: 'M12 5v16M12 5C9 2 4 3 2 4v15c3-1 7-1 10 2 3-3 7-3 10-2V4c-2-1-7-2-10 1Z',
 path: 'M5 5h11a4 4 0 0 1 0 8H8a4 4 0 0 0 0 8h11M5 2v6M2 5h6M16 18l3 3-3 3',
 library: 'M4 3h4v18H4ZM11 3h4v18h-4ZM18 4l3-1 4 17-3 1Z',
 chart: 'M4 3v18h17M8 16v-5m5 5V6m5 10V9',
 calendar: 'M5 5h16v16H5ZM5 10h16M9 3v4m8-4v4',
 spark: 'm12 2 3 7 7 3-7 3-3 7-3-7-7-3 7-3ZM20 2v4M18 4h4',
 users: 'M16 21v-3a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v3M16 4a4 4 0 0 1 0 8m4 9v-3a4 4 0 0 0-3-4M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
 user: 'M20 21v-3a6 6 0 0 0-6-6h-4a6 6 0 0 0-6 6v3M16 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
 play: 'm10 8 6 4-6 4ZM22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
 video: 'M3 5h13v14H3ZM16 10l6-4v12l-6-4',
 edit: 'm14 3 7 7M3 21l6-1L22 7l-5-5L4 15ZM3 21l1-6 5 5',
 list: 'M8 5h13M8 12h13M8 19h13M3 5h.01M3 12h.01M3 19h.01',
 arrow: 'M4 12h16m-6-6 6 6-6 6', chevron: 'm9 5 7 7-7 7', menu: 'M3 6h18M3 12h18M3 18h18',
 trash: 'M5 7h16M10 7V4h6v3M7 7l1 14h10l1-14M11 11v6m4-6v6',
 layers: 'm12 2 10 6-10 6L2 8Zm-10 11 10 6 10-6M2 18l10 6 10-6',
 empty: 'M8 3h8l5 7v10H3V10Zm-5 7h6l1 3h4l1-3h6', lock: 'M6 10V7a6 6 0 0 1 12 0v3M4 10h16v11H4Zm8 5v2',
}
</script>
<template><svg :width="size" :height="size" viewBox="0 0 26 26" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="paths[name] || paths.book" /></svg></template>
