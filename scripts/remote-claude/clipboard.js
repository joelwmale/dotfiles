// Only read an image on an explicit paste. Never follow a path from clipboard text.
ObjC.import("AppKit");
function run() {
    const board = $.NSPasteboard.generalPasteboard;
    const types = board.types.js.map(x => x.js);
    if (types.includes("public.utf8-plain-text") && !types.includes("public.file-url")) return;
    let data;
    if (types.includes("public.png")) {
        data = board.dataForType($("public.png"));
    } else if (types.includes("public.tiff") || types.includes("public.file-url")) {
        let image;
        if (types.includes("public.tiff")) {
            image = $.NSImage.alloc.initWithData(board.dataForType($("public.tiff")));
        } else {
            const url = $.NSURL.URLWithString(board.stringForType($("public.file-url")));
            if (!url.isFileURL || !/\.(png|jpe?g|webp|gif|heic|tiff?)$/i.test(url.path.js)) return;
            image = $.NSImage.alloc.initWithContentsOfURL(url);
        }
        if (!image.isValid) throw Error("Invalid image");
        const bitmap = $.NSBitmapImageRep.imageRepWithData(image.TIFFRepresentation);
        data = bitmap.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $({}));
    } else return;
    if (!data.length || data.length > 16*1024*1024) throw Error("Invalid image or over 16 MiB");
    $.NSFileHandle.fileHandleWithStandardOutput.writeData(data);
}
