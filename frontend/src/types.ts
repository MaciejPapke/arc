export interface Vec2 {
  x: number
  y: number
}

export interface Wall {
  id: string
  storey_id: string
  start: Vec2
  end: Vec2
  thickness: number
  height: number
}

export interface Opening {
  id: string
  wall_id: string
  kind: 'door' | 'window'
  position: number
  clear_width: number
  clear_height: number
  sill_height: number
}

export interface Room {
  id: string
  storey_id: string
  name: string
  number: string
  polygon: Vec2[]
  area_target?: number | null
  adjacent_to: string[]
}

export interface Slab {
  id: string
  storey_id: string
  polygon: Vec2[]
  thickness: number
  offset: number
}

export interface Roof {
  id: string
  storey_id: string
  kind: 'flat' | 'gable'
  polygon: Vec2[]
  thickness: number
  offset: number
  slope: number
}

export interface Storey {
  id: string
  name: string
  z: number
  walls: Wall[]
  openings: Opening[]
  rooms: Room[]
  slabs: Slab[]
  roofs: Roof[]
}

export interface Project {
  id: string
  name: string
  storeys: Storey[]
  version: string
}

export interface Facts {
  storeys: number
  walls: number
  openings: number
  rooms: number
  slabs: number
  roofs: number
  total_wall_length: number
  total_floor_area: number
  room_areas: Record<string, number>
}
