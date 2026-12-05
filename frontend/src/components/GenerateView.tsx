import { useEffect, useRef, useState } from 'react'
import { scriptgen, streamGeneration, type CriticReport, type PlaytestResult, type ScriptGenResult } from '../api'

type Step = 'form' | 'running' | 'done' | 'failed'

interface Props {
  onExit: () => void
  onPlay: (scriptId: string) => void
}

export default function GenerateView({ onExit, onPlay }: Props) {
  const [step, setStep] = useState<Step>('form')
  const [theme, setTheme] = useState('')
  const [players, setPlayers] = useState(5)
  const [mode, setMode] = useState('roleplay')
  const [difficulty, setDifficulty] = useState('medium')
  const [durationHint, setDurationHint] = useState('')
  const [titleHint, setTitleHint] = useState('')

  const [lines, setLines] = useState<string[]>([])
  const [result, setResult] = useState<ScriptGenResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const logRef = useRef<HTMLDivElement>(null)
  const closeRef = useRef<(() => void) | null>(null)

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight })
  }, [lines])

  useEffect(() => () => closeRef.current?.(), [])

  const start = async () => {
    if (!theme.trim()) return
    setStep('running')
    setLines([])
    setError(null)
    try {
      const job = await scriptgen.start({
        theme: theme.trim(),
        players,
        mode,
        difficulty,
        duration_hint: durationHint,
        title_hint: titleHint,
      })
      closeRef.current = streamGeneration(
        job.job_id,
        (line) => setLines((ls) => [...ls, line]),
        (status, err, res) => {
          if (status === 'done' && res) {
            setResult(res)
            setStep('done')
          } else {
            setError(err ?? '生成失败')
            setStep('failed')
          }
        },
      )
    } catch (e) {
      setError(`启动失败：${(e as Error).message}`)
      setStep('failed')
    }
  }

  return (
    <main className="generate">
      <div className="game-topbar">
        <h2>AI 剧本工坊</h2>
        <button className="link" onClick={onExit}>← 返回大厅</button>
      </div>

      {step === 'form' && (
        <section className="panel gen-form">
          <h3>定制你的剧本</h3>
          <label>
            题材（自由描述）
            <textarea
              value={theme}
              onChange={(e) => setTheme(e.target.value)}
              placeholder="如：民国戏班、暴风雪山庄、深夜食堂、太空站……"
              rows={3}
            />
          </label>
          <div className="gen-row">
            <label>
              嫌疑人数
              <input
                type="number"
                min={2}
                max={8}
                value={players}
                onChange={(e) => setPlayers(Number(e.target.value))}
              />
            </label>
            <label>
              玩法
              <select value={mode} onChange={(e) => setMode(e.target.value)}>
                <option value="roleplay">扮演模式（可选凶手位）</option>
                <option value="investigation">侦探模式</option>
              </select>
            </label>
            <label>
              难度
              <select value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
                <option value="easy">简单</option>
                <option value="medium">中等</option>
                <option value="hard">困难</option>
              </select>
            </label>
          </div>
          <div className="gen-row">
            <label>
              时长提示（可选）
              <input value={durationHint} onChange={(e) => setDurationHint(e.target.value)} placeholder="如：3小时" />
            </label>
            <label>
              标题意向（可选）
              <input value={titleHint} onChange={(e) => setTitleHint(e.target.value)} placeholder="如：梨园惊变" />
            </label>
          </div>
          <button className="primary big" disabled={!theme.trim()} onClick={start}>
            开始生成（约 20+ 次 AI 调用）
          </button>
        </section>
      )}

      {step === 'running' && (
        <section className="panel gen-running">
          <h3>生成中…</h3>
          <div className="gen-log" ref={logRef}>
            {lines.map((l, i) => (
              <p key={i}>{l}</p>
            ))}
            <p className="hint">▍流水线运转中，通常需要 1-3 分钟</p>
          </div>
        </section>
      )}

      {step === 'done' && result && (
        <section className="panel gen-result">
          <h3>《{result.script.title}》已就绪</h3>
          <p className="hint">
            {result.script.characters} 角色 / {result.script.facts} 事实 / {result.script.clues} 线索
            {result.repair_rounds > 0 && ` · 硬门修复 ${result.repair_rounds} 轮`}
          </p>

          {result.critic && <CriticBars report={result.critic} />}
          {result.playtest && <PlaytestCard report={result.playtest} />}

          {result.warnings.length > 0 && (
            <div className="gen-warnings">
              {result.warnings.map((w, i) => (
                <p key={i} className="bad">⚠ {w}</p>
              ))}
            </div>
          )}

          <div className="modal-actions">
            <button onClick={onExit}>返回大厅</button>
            <button className="primary" onClick={() => onPlay(result.script.id)}>
              开玩《{result.script.title}》→
            </button>
          </div>
        </section>
      )}

      {step === 'failed' && (
        <section className="panel gen-result">
          <h3>生成失败</h3>
          <p className="error">{error}</p>
          <div className="modal-actions">
            <button onClick={() => setStep('form')}>← 修改参数重试</button>
            <button onClick={onExit}>返回大厅</button>
          </div>
        </section>
      )}
    </main>
  )
}

function CriticBars({ report }: { report: CriticReport }) {
  const axes: Array<[string, number]> = [
    ['可解性', report.solvability],
    ['动机强度', report.motive_strength],
    ['红鲱鱼平衡', report.red_herring_balance],
    ['目标自洽', report.goal_coherence],
  ]
  return (
    <div className="critic-card">
      <h4>
        质检评分：<span className="grade">{report.overall}</span>（{report.verdict}）
      </h4>
      {axes.map(([name, value]) => (
        <div key={name} className="critic-row">
          <span className="critic-name">{name}</span>
          <span className="bar"><span style={{ width: `${value * 10}%` }} /></span>
          <span>{value}</span>
        </div>
      ))}
      {report.issues.length > 0 && (
        <ul className="critic-issues">
          {report.issues.map((issue, i) => (
            <li key={i}>{issue}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

function PlaytestCard({ report }: { report: PlaytestResult }) {
  return (
    <div className="playtest-card">
      <h4>
        引擎试玩：{report.solved ? '✓ 收敛' : '✗ 未收敛'}（难度 {report.difficulty}）
      </h4>
      <p className="hint">
        {report.turns_used} 轮行动 · 搜获线索 {report.clues_found}（关键 {report.required_clues_found}）· 提问 {report.questions_asked}
      </p>
      <details>
        <summary>试玩轨迹</summary>
        <ul>
          {report.trace.map((t, i) => (
            <li key={i}>{t}</li>
          ))}
        </ul>
      </details>
    </div>
  )
}
