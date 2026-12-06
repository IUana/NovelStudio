"use client";

import React, { useEffect } from "react";
import { Group, Panel, Separator, usePanelRef } from "react-resizable-panels";
import { useStudioStore } from "@/store/useStudioStore";
import { TooltipProvider } from "@/components/ui/primitives";
import { TopCapsuleBar } from "./TopCapsuleBar";
import { LeftWorkspaceSidebar } from "./LeftWorkspaceSidebar";
import { WriterManuscriptCanvas } from "./WriterManuscriptCanvas";
import { DirectorStageView } from "./DirectorStageView";
import { KnowledgeExplorer } from "./KnowledgeExplorer";
import { SeriesView } from "./SeriesView";
import { OnboardTakeoverHub } from "./OnboardTakeoverHub";
import { RightArtifactDrawer } from "./RightArtifactDrawer";
import { ProjectLauncherModal } from "./ProjectLauncherModal";
import { ExportBookModal } from "./ExportBookModal";
import { Sparkles } from "lucide-react";

export function StudioShell() {
  const {
    bookTitle,
    workspaceMode,
    centerView,
    zenMode,
    toggleZenMode,
    toastMessage,
  } = useStudioStore();

  useEffect(() => {
    if (bookTitle) {
      document.title = `AI Novel Studio · 《${bookTitle}》创作台`;
    }
  }, [bookTitle]);

  const leftPanelRef = usePanelRef();
  const rightPanelRef = usePanelRef();

  useEffect(() => {
    if (zenMode) {
      leftPanelRef.current?.collapse();
      rightPanelRef.current?.collapse();
    } else {
      leftPanelRef.current?.expand();
      rightPanelRef.current?.expand();
    }
  }, [zenMode, leftPanelRef, rightPanelRef]);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "\\") {
        e.preventDefault();
        toggleZenMode();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [toggleZenMode]);

  const renderCenterCanvas = () => {
    if (centerView === "onboard") {
      return <OnboardTakeoverHub />;
    }
    if (centerView === "knowledge") {
      return <KnowledgeExplorer />;
    }
    if (centerView === "series") {
      return <SeriesView />;
    }
    if (
      workspaceMode === "director" ||
      centerView === "bible" ||
      centerView === "outline" ||
      centerView === "style" ||
      centerView === "impact"
    ) {
      return <DirectorStageView />;
    }
    return <WriterManuscriptCanvas />;
  };

  return (
    <TooltipProvider delayDuration={180}>
      <div className="flex h-screen w-screen flex-col overflow-hidden bg-[#F7F6F3]">
        <TopCapsuleBar />

        <div className="flex-1 overflow-hidden px-2 pb-2">
          <Group orientation="horizontal" className="h-full w-full">
            <Panel
              id="left-sidebar"
              panelRef={leftPanelRef}
              defaultSize="19%"
              minSize="14%"
              maxSize="28%"
              collapsible
              collapsedSize="0%"
              className="h-full overflow-hidden"
            >
              <LeftWorkspaceSidebar />
            </Panel>

            <Separator className="group relative flex w-1.5 items-center justify-center focus:outline-none">
              <div className="h-10 w-0.5 rounded-full bg-transparent transition-colors group-hover:bg-[#5654C7]/35 group-data-[separator=active]:bg-[#5654C7]" />
            </Separator>

            <Panel
              id="center-canvas"
              defaultSize="55%"
              minSize="38%"
              className="h-full overflow-hidden rounded-2xl border border-black/[0.065] bg-[#FCFBF9] shadow-[0_2px_16px_rgba(38,35,30,0.04)]"
            >
              {renderCenterCanvas()}
            </Panel>

            <Separator className="group relative flex w-1.5 items-center justify-center focus:outline-none">
              <div className="h-10 w-0.5 rounded-full bg-transparent transition-colors group-hover:bg-[#5654C7]/35 group-data-[separator=active]:bg-[#5654C7]" />
            </Separator>

            <Panel
              id="right-drawer"
              panelRef={rightPanelRef}
              defaultSize="26%"
              minSize="20%"
              maxSize="38%"
              collapsible
              collapsedSize="0%"
              className="h-full overflow-hidden"
            >
              <RightArtifactDrawer />
            </Panel>
          </Group>
        </div>

        {/* Modals: Multi-Book Launcher (New / Continuation / Outline) & Export */}
        <ProjectLauncherModal />
        <ExportBookModal />

        {toastMessage && (
          <div className="pointer-events-none fixed bottom-5 left-1/2 z-50 -translate-x-1/2">
            <div className="inline-flex items-center gap-2 rounded-full border border-black/[0.08] bg-[#26231E]/95 px-4 py-2 text-xs font-medium text-[#FCFBF9] shadow-[0_8px_28px_rgba(0,0,0,0.18)] backdrop-blur-md">
              <Sparkles className="h-3.5 w-3.5 text-[#A5A4F3]" />
              <span>{toastMessage}</span>
            </div>
          </div>
        )}
      </div>
    </TooltipProvider>
  );
}
