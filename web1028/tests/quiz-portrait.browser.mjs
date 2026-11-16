// Run after student-quiz.browser.mjs against its isolated fixture.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
const {chromium}=createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const browser=await chromium.launch({channel:'msedge',headless:false})
try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),base='http://127.0.0.1:8032'
 const errors=[];page.on('pageerror',e=>errors.push(e.message))
 await page.request.post(base+'/api/auth/login',{data:{username:'student',password:'Student123!',role:'student'}})
 await page.goto(base+'/#/student/student-twin')
 await page.getByRole('region',{name:'正式测验证据'}).waitFor()
 assert.match(await page.locator('[data-dimension="quiz"] strong').innerText(),/60.0/)
 const p=await (await page.request.get(base+'/api/student/student-twin')).json()
 assert.equal(p.quizSummary.value,.6)
 await page.getByRole('link',{name:'查看本次作答与解析 →',exact:true}).click()
 await page.getByText('已提交 · 得分 7.5 / 12.5',{exact:true}).waitFor()
 await page.goto(base+'/#/student/student-twin')
 await page.getByRole('region',{name:'正式测验证据'}).waitFor()
 await page.setViewportSize({width:390,height:844})
 await page.waitForFunction(()=>getComputedStyle(document.querySelector('#app-sidebar')).visibility==='hidden')
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
 await page.screenshot({path:'../.runtime/qa/quiz-portrait-mobile.png',fullPage:true})
 const teacher=await browser.newContext()
 await teacher.request.post(base+'/api/auth/login',{data:{username:'teacher',password:'Teacher123!',role:'teacher'}})
 const response=await teacher.request.get(base+'/api/teacher/courses/'+p.quizSummary.tests[0].courseId+'/quiz-learning')
 assert.equal(response.status(),200)
 assert.equal((await response.json()).quiz.value,.6)
 assert.deepEqual(errors,[])
 console.log('PASS headed Edge: formal quiz radar 60, evidence/result navigation, mobile, teacher scoped summary 60%')
} finally {await browser.close()}
