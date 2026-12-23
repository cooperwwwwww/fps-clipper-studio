-- Uses the Resolve connection provided by its internal scripting environment.
-- Run from Workspace > Scripts > Utility, or dofile from the Fusion Lua console.
local r = resolve
if not r and app and app.GetResolve then r = app:GetResolve() end
if not r and fu and fu.GetResolve then r = fu:GetResolve() end
assert(r, 'Run this script inside DaVinci Resolve, using its Lua console or Scripts menu.')
local pm = assert(r:GetProjectManager(), 'Project manager unavailable')
local previous = pm:GetCurrentProject()
if previous then assert(pm:SaveProject(), 'Could not save your current project; stopped.') end

-- Always create a new project. Do not change or delete existing timelines.
local name = plan.name .. ' ' .. os.date('%Y-%m-%d %H%M%S')
local project = pm:CreateProject(name)
assert(project, 'Could not create a fresh project; no existing project was edited.')
local function check(ok, message) assert(ok, message) end
local function number(value)
    if type(value) == 'number' then return value end
    return tonumber(tostring(value):match('[%d%.]+'))
end
local function execute()
    check(project:SetSetting('timelineFrameRate', tostring(plan.settings.fps)), 'Cannot set timeline FPS')
    check(project:SetSetting('timelineResolutionWidth', tostring(plan.settings.width)), 'Cannot set width')
    check(project:SetSetting('timelineResolutionHeight', tostring(plan.settings.height)), 'Cannot set height')
    local pool = assert(project:GetMediaPool(), 'Media pool unavailable')
    local imported, specs = {}, {}
    -- Import and validate every range before creating the timeline.
    for _, s in ipairs(plan.segments) do
        if not imported[s.file] then
            local items = pool:ImportMedia({s.file})
            assert(items and #items == 1, 'Cannot import ' .. s.file)
            imported[s.file] = items[1]
        end
        local item = imported[s.file]
        local props = item:GetClipProperty()
        local sourceFPS = assert(number(props.FPS), 'Source FPS missing: ' .. s.file)
        assert(sourceFPS > 0, 'Invalid source FPS: ' .. s.file)
        local frames = assert(number(props.Frames), 'Source frame count missing: ' .. s.file)
        local first = math.floor(s['in'] * sourceFPS + 0.5)
        -- Plan out-points are exclusive. Resolve endFrame is inclusive.
        local finish = s.out and math.floor(s.out * sourceFPS + 0.5) or frames
        assert(first >= 0 and finish <= frames and finish > first, 'Cut outside source duration: ' .. s.file)
        specs[#specs + 1] = {mediaPoolItem=item, startFrame=first, endFrame=finish-1}
    end
    local timeline = assert(pool:CreateEmptyTimeline('Apex Highlights'), 'Cannot create timeline')
    check(project:SetCurrentTimeline(timeline), 'Cannot select timeline')
    check(timeline:SetStartTimecode('00:00:00:00'), 'Cannot set start timecode')
    local count = 0
    for i, spec in ipairs(specs) do
        local added = pool:AppendToTimeline({spec})
        assert(added and #added >= 1, 'Cannot append segment ' .. i)
        local video = nil
        for _, item in ipairs(added) do
            local track = item:GetTrackTypeAndIndex()
            if track and track[1] == 'video' then video = item end
        end
        -- Some builds only return the video item from an append with linked audio.
        video = video or added[1]
        local s = plan.segments[i]
        check(timeline:AddMarker(video:GetStart() - timeline:GetStartFrame(), 'Blue', s.label, s.note, 1), 'Cannot add review marker')
        if s.zoom ~= 1 then
            check(video:SetProperty({ZoomX=s.zoom, ZoomY=s.zoom}), 'Cannot set segment zoom')
        end
        count = count + 1
    end
    check(pm:SaveProject(), 'Could not save new highlight project')
    local drp = plan.export_dir .. '/' .. name .. '.drp'
    check(pm:ExportProject(name, drp, false), 'Could not export editable project copy')
    local renderReady = false
    local formats = project:GetRenderFormats() or {}
    local mp4 = nil
    for _, extension in pairs(formats) do if extension == 'mp4' then mp4 = 'mp4' end end
    if mp4 then
        local codecs = project:GetRenderCodecs(mp4) or {}
        local codec = nil
        for label, id in pairs(codecs) do
            if tostring(label):lower():find('h.264', 1, true) then codec = id; break end
        end
        if codec and project:SetCurrentRenderFormatAndCodec(mp4, codec) then
            renderReady = project:SetCurrentRenderMode(1) and project:SetRenderSettings({
                TargetDir=plan.export_dir, CustomName=name, SelectAllFrames=true,
                ExportVideo=true, ExportAudio=true, FormatWidth=plan.settings.width,
                FormatHeight=plan.settings.height, FrameRate=plan.settings.fps,
                VideoQuality='High', ReplaceExistingFilesInPlace=false
            })
        end
    end
    if plan.queue_render then
        assert(renderReady, 'Timeline saved, but MP4 render settings need manual configuration.')
        assert(project:AddRenderJob(), 'Timeline saved, but could not queue export.')
    end
    check(pm:SaveProject(), 'Could not save export settings')
    r:OpenPage('edit')
    local report = assert(io.open(plan.export_dir .. '/last-build.txt', 'w'))
    report:write('Project: ' .. name .. '\nSegments: ' .. count .. '\nProject copy: ' .. drp ..
                 '\nMP4 prepared: ' .. tostring(renderReady) .. '\nPlayback: never started\n')
    report:close()
    print('Apex helper: built ' .. count .. ' segment(s). Project: ' .. name)
    print('Editable backup: ' .. drp .. '. Playback and rendering were not started.')
    if not renderReady then print('Choose your available format/codec on the Deliver page.') end
end
local ok, err = pcall(execute)
if not ok then
    pm:SaveProject() -- Keep the new project for diagnosis; no deletes.
    if previous then pm:LoadProject(previous:GetName()) end
    error('Apex helper stopped: ' .. tostring(err))
end
