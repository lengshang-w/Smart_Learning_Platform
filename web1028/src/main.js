import { createApp } from 'vue'
import './styles.css'
import App from './App.vue'
import router from './router'

// Business modules can import Element Plus / ECharts when they are connected.
createApp(App).use(router).mount('#app')
