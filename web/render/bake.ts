// Runs a scene once in Rapier 2D and writes what moved as keyframes and impact events, so nothing that plays an
// animation needs a physics engine. Reads one JSON request on stdin (animation.py's) and writes the motion on stdout.
import RAPIER from '@dimforge/rapier2d-deterministic-compat'
import { readFileSync } from 'node:fs'

type Ask = {
  scene: {
    pixelsPerMetre: number
    floor: number
    gravity: number
    seconds: number
    x: number
    y: number
    vx: number
    vy: number
    spin: number
    angle: number
  }
  physics: {
    radius: number | null
    length: number | null
    mass: number
    friction: number
    restitution: number
    linearDamping: number
    angularDamping: number
    squash: { perMetrePerSecond: number; max: number; seconds: number } | null
  }
}

const STEP = 1 / 240
// Slower than this at landing is rolling or settling, not a hit.
const IMPACT = 0.35

await RAPIER.init()
const { scene, physics } = JSON.parse(readFileSync(0, 'utf8')) as Ask
const world = new RAPIER.World({ x: 0, y: -scene.gravity })
world.timestep = STEP
type Frame = [number, number, number, number]
const scale = scene.pixelsPerMetre

// Keyframes: only those a straight line cannot stand in for (0.6 px, 1.5 degrees).
const round = (n: number) => Math.round(n * 1000) / 1000
function thin(frames: Frame[]) {
  const keep = new Set([0, frames.length - 1])
  const spans: [number, number][] = [[0, frames.length - 1]]
  while (spans.length) {
    const [a, z] = spans.pop()!
    let worst = 1
    let at = -1
    for (let i = a + 1; i < z; i++) {
      const u = (i - a) / (z - a)
      const off = (k: 1 | 2 | 3) => Math.abs(frames[i]![k] - (frames[a]![k] + u * (frames[z]![k] - frames[a]![k])))
      const error = Math.max(off(1) / 0.6, off(2) / 0.6, off(3) / 1.5)
      if (error > worst) [worst, at] = [error, i]
    }
    if (at >= 0) {
      keep.add(at)
      spans.push([a, at], [at, z])
    }
  }
  return [...keep].sort((a, b) => a - b).map(i => frames[i]!.map(round))
}

// Something hung from a pivot: let go at the scene's angle and left to swing for the scene's seconds. Each key is the
// time and, last, the angle from hanging straight, in degrees; x and y are unused.
if (physics.length !== null) {
  const start = (scene.angle * Math.PI) / 180
  const pivot = world.createRigidBody(RAPIER.RigidBodyDesc.fixed())
  const at = { x: physics.length * Math.sin(start), y: -physics.length * Math.cos(start) }
  const weight = world.createRigidBody(
    RAPIER.RigidBodyDesc.dynamic()
      .setTranslation(at.x, at.y)
      .setRotation(start)
      .setAngularDamping(physics.angularDamping)
      .setLinearDamping(physics.linearDamping),
  )
  world.createCollider(RAPIER.ColliderDesc.ball(0.05).setMass(physics.mass), weight)
  world.createImpulseJoint(RAPIER.JointData.revolute({ x: 0, y: 0 }, { x: 0, y: physics.length }), pivot, weight, true)
  const swung: Frame[] = []
  for (let step = 0; step * STEP <= scene.seconds; step++) {
    const p = weight.translation()
    swung.push([step * STEP, 0, 0, (Math.atan2(p.x, -p.y) * 180) / Math.PI])
    world.step()
  }
  process.stdout.write(JSON.stringify({ keys: thin(swung), impacts: [] }))
  process.exit(0)
}
const radius = physics.radius!

// The floor runs past anywhere the body can get to from where it starts; its top is at y = 0.
const reach = 100 + Math.abs(scene.x) + Math.abs(scene.vx) * scene.seconds + 4000 / scene.pixelsPerMetre
world.createCollider(
  RAPIER.ColliderDesc.cuboid(reach, 0.05).setTranslation(0, -0.05).setFriction(physics.friction).setRestitution(physics.restitution),
)
const ball = world.createRigidBody(
  RAPIER.RigidBodyDesc.dynamic()
    .setTranslation(scene.x, scene.y)
    .setLinvel(scene.vx, scene.vy)
    .setAngvel(scene.spin)
    .setLinearDamping(physics.linearDamping)
    .setAngularDamping(physics.angularDamping)
    .setCcdEnabled(true),
)
world.createCollider(
  RAPIER.ColliderDesc.ball(radius).setMass(physics.mass).setFriction(physics.friction).setRestitution(physics.restitution),
  ball,
)

const frames: Frame[] = []
const impacts: { t: number; speed: number; seconds: number; squash: number }[] = []
let held = 0 // time added while the ball gives on impact
let angle = 0
let falling = 0
let still = 0
for (let step = 0; step * STEP <= scene.seconds; step++) {
  const at = ball.translation()
  const v = ball.linvel()
  // Screen space: y down, clockwise degrees, never wrapped.
  const row: Frame = [step * STEP + held, at.x * scale, scene.floor - at.y * scale, (-angle * 180) / Math.PI]
  frames.push(row)
  // A fall that has stopped, whether it turned round or (with no bounce) just ended.
  if (falling < -IMPACT && v.y > -0.05) {
    const give = physics.squash
    const squash = give ? Math.min(give.max, -falling * give.perMetrePerSecond) : 0
    const seconds = give ? give.seconds * (0.5 + (0.5 * squash) / (give.max || 1)) : 0
    impacts.push({ t: row[0], speed: -falling, seconds, squash })
    for (let u = STEP; u <= seconds; u += STEP) frames.push([row[0] + u, row[1], row[2], row[3]])
    held += seconds
  }
  falling = v.y
  // At rest means lying on the floor, not only slow: a fall in weak gravity starts slowly.
  still = at.y < radius + 0.01 && Math.hypot(v.x, v.y) < 0.03 && Math.abs(ball.angvel()) * radius < 0.03 ? still + 1 : 0
  if (still > 60) break
  angle += ball.angvel() * STEP
  world.step()
}

const keys = thin(frames)
process.stdout.write(
  JSON.stringify({
    keys,
    impacts: impacts.map(h => ({ t: round(h.t), speed: round(h.speed), seconds: round(h.seconds), squash: round(h.squash) })),
  }),
)
