'use client';
import { createContext, useContext } from 'react';
import { Entity, ProjectDetail, Role } from '../lib/api';
export interface ProjectContextValue extends ProjectDetail { role: Role; mutate: (path: string, payload?: Entity, method?: string) => Promise<Entity>; refresh: () => Promise<void> }
export const ProjectContext = createContext<ProjectContextValue | null>(null);
export function useProject() { const v = useContext(ProjectContext); if (!v) throw new Error('Project context is required'); return v; }
