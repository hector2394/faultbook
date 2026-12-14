import console from 'node:console'
import process from 'node:process'

export default class FirstAttemptReporter {
  onTestRunEnd(modules) {
    for (const module of modules) {
      for (const test of module.children.allTests('passed')) {
        const attempt = test.diagnostic()
        if (attempt?.retryCount === 0 && attempt.repeatCount === 0 && !test.options.fails) continue
        console.error(
          `Required tests must pass on their first and only attempt: ${module.relativeModuleId} › ${test.fullName}`,
        )
        process.exitCode = 1
      }
    }
  }
}
