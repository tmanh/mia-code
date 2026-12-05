"""Photo-based editorial Pin layouts with an independently movable heading group."""
import argparse
import math
from pathlib import Path
from urllib.parse import urlparse
from PIL import Image,ImageDraw,ImageFilter,ImageFont,ImageOps

PHOTO_LAYOUTS=('editorial_photo_hero','editorial_photo_masthead','editorial_photo_duo')
DUO_LAYOUTS=('editorial_photo_duo',)
LAYOUTS=('editorial_hero','editorial_masthead',*PHOTO_LAYOUTS)
TEXT_LIMITS={'eyebrow':80,'headline':40,'subhead':80,'caption':100}


def font(kind,size):
    root=Path('/System/Library/Fonts/Supplemental')
    names={'display':['Didot.ttc','Georgia.ttf'],'italic':['Georgia Italic.ttf'],'sans':['Verdana Bold.ttf','Arial Bold.ttf'],'serif':['Georgia.ttf']}
    candidates=[root/name for name in names[kind]]
    candidates.append(Path('/usr/share/fonts/truetype/dejavu')/('DejaVuSans-Bold.ttf' if kind=='sans' else 'DejaVuSerif-Italic.ttf' if kind=='italic' else 'DejaVuSerif.ttf'))
    path=next((str(path) for path in candidates if path.exists()),None)
    return ImageFont.truetype(path,size) if path else ImageFont.load_default()


def validate_text(value,title):
    if value is None:value={'headline':title}
    if not isinstance(value,dict):raise ValueError('Enter valid editorial heading text')
    result={key:str(value.get(key,'')) for key in TEXT_LIMITS}
    if not result['headline'].strip():raise ValueError('Add the editorial headline')
    if any(len(result[key])>limit for key,limit in TEXT_LIMITS.items()):raise ValueError('Shorten the editorial heading text')
    return result


def validate_crop(value):
    if value is None:return None
    if not isinstance(value,(list,tuple)) or len(value)!=4 or not all(type(x) in (int,float) and math.isfinite(x) for x in value):
        raise ValueError('Choose a valid photo crop')
    left,top,right,bottom=value
    if not (0<=left<right<=1 and 0<=top<bottom<=1):raise ValueError('Photo crop must stay inside the source image')
    return list(value)


def crop_photo(image,crop):
    if not crop:return image.copy()
    return image.crop(tuple(round(value*(image.width if index%2==0 else image.height)) for index,value in enumerate(crop)))


def centered(draw,text,kind,size,y,color,width=880):
    chosen=font(kind,size)
    while draw.textbbox((0,0),text,font=chosen)[2]-draw.textbbox((0,0),text,font=chosen)[0]>width-24 and size>18:
        size-=1;chosen=font(kind,size)
    bounds=draw.textbbox((0,0),text,font=chosen)
    draw.text(((width-(bounds[2]-bounds[0]))/2-bounds[0],y-bounds[1]),text,font=chosen,fill=color)


def render_layers(source,title,url,ink,paper,layout,editorial_text,text_position=None,second=None):
    if layout not in LAYOUTS:raise ValueError('Choose an editorial layout')
    text=validate_text(editorial_text,title)
    if layout in PHOTO_LAYOUTS:return render_photo_layers(source,text,url,ink,paper,layout,text_position,second)
    base=Image.new('RGBA',(1000,1500),paper);draw=ImageDraw.Draw(base)
    gold='#ad8545'
    draw.rectangle((20,20,979,1479),outline=ink,width=2)
    draw.rectangle((30,30,969,1469),outline=gold,width=1)
    box=(52,52,948,810) if layout=='editorial_hero' else (60,560,940,1360)
    shadow=Image.new('RGBA',base.size,(0,0,0,0));sd=ImageDraw.Draw(shadow)
    sd.rectangle((box[0]-7,box[1]-2,box[2]+10,box[3]+13),fill=(34,25,15,75))
    base=Image.alpha_composite(base,shadow.filter(ImageFilter.GaussianBlur(7)))
    draw=ImageDraw.Draw(base);draw.rectangle((box[0]-8,box[1]-8,box[2]+8,box[3]+8),fill='#fffef9',outline=gold,width=1)
    base.paste(ImageOps.fit(source.convert('RGB'),(box[2]-box[0],box[3]-box[1])),box[:2])
    draw=ImageDraw.Draw(base)
    footer=(40,1400,960,1462) if layout=='editorial_hero' else (40,1408,960,1470)
    draw.rectangle(footer,fill=ink)
    brand=(urlparse(url).hostname or '').upper()
    if brand:
        f=font('sans',28);bounds=draw.textbbox((0,0),brand,font=f);brand_width=bounds[2]-bounds[0]
        brand_x=(1000-brand_width)//2
        draw.text((brand_x,footer[1]+18-bounds[1]),brand,font=f,fill=paper)
        left_guide_end=brand_x-28
        right_guide_start=brand_x+brand_width+28
    else:
        # Reserve the center for the separately rendered website text.
        left_guide_end, right_guide_start = 180, 820
    draw.line((67,footer[1]+31,left_guide_end,footer[1]+31),fill=gold,width=2)
    draw.line((right_guide_start,footer[1]+31,933,footer[1]+31),fill=gold,width=2)
    layer=Image.new('RGBA',(880,440),(0,0,0,0));text_draw=ImageDraw.Draw(layer)
    centered(text_draw,text['eyebrow'],'italic',78,0,ink)
    centered(text_draw,text['headline'].upper(),'display',236,93,ink)
    centered(text_draw,text['subhead'].upper(),'sans',30,312,ink)
    centered(text_draw,text['caption'],'italic',35,373,ink)
    default={'x':60,'y':866 if layout=='editorial_hero' else 70}
    position=text_position if text_position is not None else default
    if not isinstance(position,dict) or not all(type(position.get(key)) in (int,float) and math.isfinite(position[key]) for key in ('x','y')):
        raise ValueError('Choose valid horizontal and vertical text positions')
    position={'x':max(0,min(120,round(position['x']))),'y':max(0,min(1060,round(position['y'])))}
    geometry={'position':position,'default_position':default,'width':880,'height':440,'canvas_width':1000,'canvas_height':1500}
    return base.convert('RGB'),layer,geometry


def photo_boxes(layout):
    if layout=='editorial_photo_hero':return [(24,24,976,1160)]
    if layout=='editorial_photo_masthead':return [(24,310,976,1446)]
    if layout=='editorial_photo_duo':return [(24,24,976,592),(24,888,976,1456)]
    raise ValueError('Choose a photo-led layout')


def render_photo_layers(source,text,url,ink,paper,layout,text_position=None,second=None):
    base=Image.new('RGB',(1000,1500),paper);draw=ImageDraw.Draw(base)
    gold='#ad8545';draw.rectangle((12,12,987,1493),outline=ink,width=2)
    boxes=photo_boxes(layout)
    for index,box in enumerate(boxes):
        draw.rectangle((box[0]-3,box[1]-3,box[2]+3,box[3]+3),fill='#fffefa',outline=gold,width=1)
        photo=second if index and second is not None else source
        base.paste(ImageOps.fit(photo.convert('RGB'),(box[2]-box[0],box[3]-box[1])),box[:2])
    layer=Image.new('RGBA',(904,250),(0,0,0,0));title=ImageDraw.Draw(layer)
    centered(title,text['eyebrow'],'italic',44,0,ink,width=904)
    centered(title,text['headline'].upper(),'display',145,48,ink,width=904)
    centered(title,text['subhead'].upper(),'sans',25,178,ink,width=904)
    centered(title,text['caption'],'italic',28,215,ink,width=904)
    top={'editorial_photo_hero':1180,'editorial_photo_masthead':38,'editorial_photo_duo':616}[layout]
    default={'x':48,'y':top};position=text_position if text_position is not None else default
    if not isinstance(position,dict) or not all(type(position.get(key)) in (int,float) and math.isfinite(position[key]) for key in ('x','y')):
        raise ValueError('Choose valid horizontal and vertical text positions')
    position={'x':max(0,min(96,round(position['x']))),'y':max(0,min(1250,round(position['y'])))}
    footer=(24,1440,976,1488) if layout=='editorial_photo_hero' else (24,1456,976,1490) if layout=='editorial_photo_masthead' else (24,1464,976,1492)
    draw.rectangle(footer,fill=ink);brand=(urlparse(url).hostname or '').upper();brand_font=font('sans',20)
    bounds=draw.textbbox((0,0),brand,font=brand_font);width=bounds[2]-bounds[0];height=bounds[3]-bounds[1]
    draw.text(((1000-width)/2-bounds[0],(footer[1]+footer[3]-height)/2-bounds[1]),brand,font=brand_font,fill=paper)
    # Count actual photo rectangles; frames, margins, text and branding are excluded.
    area=sum((right-left)*(bottom-top) for left,top,right,bottom in boxes)
    geometry={'position':position,'default_position':default,'width':904,'height':250,'canvas_width':1000,'canvas_height':1500,'photo_bounds':boxes,'photo_area_pixels':area,'photo_coverage':area/1_500_000}
    return base,layer,geometry


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--photo',required=True);parser.add_argument('--second-photo');parser.add_argument('--output',required=True)
    parser.add_argument('--layout',choices=LAYOUTS,default='editorial_photo_hero')
    parser.add_argument('--headline',required=True);parser.add_argument('--eyebrow',default='');parser.add_argument('--subhead',default='');parser.add_argument('--caption',default='')
    parser.add_argument('--site',required=True);parser.add_argument('--ink',default='#741d2d');parser.add_argument('--paper',default='#fff6e6');parser.add_argument('--crop',help='Normalized left,top,right,bottom, e.g. 0,0.17,1,0.92')
    args=parser.parse_args();crop=validate_crop([float(x) for x in args.crop.split(',')]) if args.crop else None
    with Image.open(args.photo) as original:photo=crop_photo(ImageOps.exif_transpose(original).convert('RGB'),crop)
    copy={key:getattr(args,key) for key in TEXT_LIMITS}
    second=Image.open(args.second_photo).convert('RGB') if args.second_photo else None
    base,layer,geometry=render_layers(photo,args.headline,args.site,args.ink,args.paper,args.layout,copy,second=second)
    base.paste(layer,(geometry['position']['x'],geometry['position']['y']),layer)
    destination=Path(args.output);destination.parent.mkdir(parents=True,exist_ok=True)
    base.save(destination)
    print(destination)


if __name__=='__main__':main()
