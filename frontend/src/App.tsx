import { useState } from 'react'
import { api, type GameInfo } from './api'
import GenerateView from './components/GenerateView'
import Lobby from './components/Lobby'
import GameView from './components/GameView'
import ReplayView from './components/ReplayView'

type View =
  | { name: 'lobby' }
  | { name: 'game'; game: GameInfo }
  | { name: 'replay'; gameId: string; title: string }
  | { name: 'generate' }

export default function App() {
  const [view, setView] = useState<View>({ name: 'lobby' })

  if (view.name === 'game') {
    return (
      <GameView
        game={view.game}
        onExit={() => setView({ name: 'lobby' })}
        onReplay={(gameId, title) => setView({ name: 'replay', gameId, title })}
      />
    )
  }

  if (view.name === 'generate') {
    return (
      <GenerateView
        onExit={() => setView({ name: 'lobby' })}
        onPlay={async (scriptId) => {
          const game = await api.createGame(scriptId)
          setView({ name: 'game', game })
        }}
      />
    )
  }

  return (
    <div className="app">
      <header className="app-header">
        <h1 onClick={() => setView({ name: 'lobby' })} style={{ cursor: 'pointer' }}>
          LockedRoom <span className="accent">AI</span>
        </h1>
        <p className="tagline">多智能体剧本杀 · 每个角色都被锁进自己的信息密室</p>
      </header>
      {view.name === 'lobby' && (
        <Lobby
          onStart={(game) => setView({ name: 'game', game })}
          onGenerate={() => setView({ name: 'generate' })}
        />
      )}
      {view.name === 'replay' && (
        <ReplayView
          gameId={view.gameId}
          title={view.title}
          onBack={() => setView({ name: 'lobby' })}
        />
      )}
    </div>
  )
}
