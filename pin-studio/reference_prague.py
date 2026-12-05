"""Photo-led editorial templates adapted from the ten supplied Prague posters.

Coordinates use the reference renderer's 1000 x 1500 design grid. Its final
canvas is 1000 x 1778. Photo masks measure visible coverage after typography.
"""
from PIL import Image, ImageDraw, ImageFilter
from reference_travel import role, travel_spec, rounded_mask


def poster(photos, roles, sample, palette, footer_bg='ink', footer_fg='paper'):
    result=travel_spec(photos,roles,sample,footer=(20,1462,980,1496),footer_bg=footer_bg,footer_fg=footer_fg)
    result['footer_font']='serif';result['footer_font_size']=28
    result['palette']=palette
    result['photo_minimum']=.70
    result['collection']='Prague editorial · photo-led'
    return result


SPECS={
 'travel_prague_after_dark':poster(('prague-night','prague-castle-night'),{
  'headline':role((40,835,960,940),'display',134,'accent',uppercase=True,label='Destination or dish'),
  'subhead':role((55,945,945,1007),'sans',59,'paper',uppercase=True,label='Bold second line'),
  'caption':role((55,1014,945,1055),'italic',35,'paper',label='Italic supporting line'),
 },('Prague','After dark','Glowing landmarks & evening walks'),('#08233e','#fff4d8','#dfb95d')),
 'travel_prague_christmas':poster(('prague-christmas',),{
  'eyebrow':role((50,39,950,86),'serif',47,'paper',uppercase=True,label='Season or occasion'),
  'headline':role((35,92,965,213),'display',156,'accent',uppercase=True,label='Destination or dish'),
  'subhead':role((50,228,950,270),'serif',39,'paper',uppercase=True,label='Festive supporting line'),
 },('Christmas in','Prague','Markets, lights & magic'),('#560a19','#fff5dc','#dfba5c')),
 'travel_prague_sunrise':poster(('prague-bridge','prague-old-town'),{
  'headline':role((40,685,960,790),'display',140,uppercase=True,label='Destination or dish'),
  'subhead':role((68,798,932,864),'italic',61,'accent',max_lines=1,label='Italic journey line'),
  'caption':role((70,888,930,922),'serif',31,'paper',label='Text on the colored banner'),
 },('Prague','from Sunrise to Sunset','20 things to do & moments to savour'),('#124b50','#fff9ec','#c8522f'),footer_bg='paper',footer_fg='ink'),
 'travel_prague_beyond':poster(('prague-tyn','prague-old-town'),{
  'eyebrow':role((36,1004,400,1065),'serif',46,max_lines=2,label='Small opening line'),
  'headline':role((33,1080,406,1190),'display',90,'accent',max_lines=2,label='Destination or dish'),
  'subhead':role((33,1202,405,1325),'sans',44,max_lines=3,label='Stacked supporting title'),
  'caption':role((36,1342,402,1409),'italic',35,max_lines=2,label='Italic detail below the title'),
 },('Explore','Prague','Castle, Charles Bridge\n& beyond','20 things to do'),('#80120e','#fff7eb','#9e2015')),
 'travel_prague_views':poster(('prague-bridge','prague-tyn'),{
  'eyebrow':role((48,625,952,670),'serif',43,'paper',uppercase=True,label='Small introduction'),
  'headline':role((35,684,965,785),'display',128,'paper',uppercase=True,label='Destination or dish'),
  'subhead':role((50,790,950,845),'italic',55,'paper',label='Italic supporting title'),
  'caption':role((78,855,922,884),'serif',27,'accent',label='Gold detail line'),
 },('Where to find','Prague’s','Beautiful Views','Rooftops, hilltops & the Vltava'),('#064b3d','#fff8e4','#d8b962'),footer_bg='paper',footer_fg='ink'),
 'travel_prague_explore':poster(('prague-old-town','prague-food','prague-bridge'),{
  'eyebrow':role((50,689,950,758),'italic',65,'accent',max_lines=1,label='Italic invitation'),
  'headline':role((36,775,964,888),'display',145,uppercase=True,label='Destination or dish'),
  'caption':role((75,904,925,928),'serif',23,label='Small supporting line'),
 },('Eat, Drink & Explore','Prague',''),('#154425','#fff8e6','#bf512c'),footer_bg='paper',footer_fg='ink'),
 'travel_prague_bucket':poster(('prague-tyn','prague-old-town','prague-bridge'),{
  'headline':role((45,677,955,774),'display',131,'accent',uppercase=True,label='Destination or dish'),
  'subhead':role((50,780,950,846),'sans',65,uppercase=True,label='Bold list headline'),
  'caption':role((106,859,894,889),'sans',29,'paper',uppercase=True,label='Text on the ribbon'),
 },('Prague','Bucket List','20 experiences to save'),('#071e34','#fff5dd','#a5261c')),
 'travel_prague_first':poster(('prague-tyn',),{
  'eyebrow':role((50,1192,950,1229),'serif',37,uppercase=True,label='Opening question'),
  'headline':role((35,1238,965,1337),'display',137,uppercase=True,label='Destination or dish'),
  'subhead':role((62,1344,938,1402),'italic',59,'accent',label='Italic call to action'),
  'caption':role((100,1411,900,1443),'serif',30,label='Detail below the headline'),
 },('First time in','Prague?','Start here.','20 sights & experiences to save'),('#173e25','#fff8e7','#a57b22')),
 'travel_prague_fairytale':poster(('prague-old-town','prague-tyn'),{
  'eyebrow':role((55,32,945,82),'italic',50,label='Italic invitation'),
  'headline':role((35,90,965,193),'display',133,uppercase=True,label='Destination or dish'),
  'subhead':role((50,202,950,237),'serif',34,uppercase=True,label='Supporting title'),
  'caption':role((65,239,935,256),'italic',16,label='Small caption above the arches'),
 },('Get lost in','Prague’s','Fairytale Old Town','Gothic towers & colourful streets'),('#65112b','#fff5ec','#b88b38')),
 'travel_prague_guide':poster(('prague-bridge','prague-old-town'),{
  'eyebrow':role((330,682,670,738),'italic',63,'accent',label='Number or opening word'),
  'subhead':role((52,744,948,781),'sans',35,uppercase=True,label='Short guide label'),
  'headline':role((30,787,970,879),'display',130,'accent',uppercase=True,label='Destination or dish'),
  'caption':role((75,891,925,922),'sans',30,'paper',uppercase=True,label='Text on the colored banner'),
 },('20','Best things to do in','Prague','Your first-visit guide'),('#164b49','#fff8e7','#bd592f'),footer_bg='paper',footer_fg='ink'),
}

SPECS['travel_prague_after_dark']['footer_font']='sans'
SPECS['travel_prague_after_dark']['sample_focus']=[{'x':.5,'y':.5,'zoom':1},{'x':.5,'y':.8,'zoom':1}]
SPECS['travel_prague_guide']['footer_font']='sans'


def draw_base(shape, photos, focus, ink, paper, accent, fitted):
    base=Image.new('RGB',(1000,1500),paper)
    coverage=Image.new('L',base.size,0)
    draw=ImageDraw.Draw(base)
    cream='#fffdf6'

    def photo(index,box,*,frame=0,arch=False,shadow=False):
        x0,y0,x1,y1=box
        if shadow:
            layer=Image.new('L',base.size,0)
            ImageDraw.Draw(layer).rectangle((x0-6,y0-3,x1+7,y1+8),fill=90)
            base.paste('#4e3827',mask=layer.filter(ImageFilter.GaussianBlur(6)))
        if frame:draw.rectangle((x0-frame,y0-frame,x1+frame-1,y1+frame-1),fill=cream)
        size=(x1-x0,y1-y0);mask=rounded_mask(size,arch=arch)
        index%=len(photos)
        base.paste(fitted(photos[index],size,focus[index] if index<len(focus) else None),box[:2],mask)
        coverage.paste(mask,box[:2])

    def line(y,start=48,end=952,color=None,width=2):draw.line((start,y,end,y),fill=color or accent,width=width)
    def diamond(y):
        line(y,48,445);line(y,555,952)
        draw.polygon(((500,y-12),(514,y),(500,y+12),(486,y)),outline=accent,width=2)

    if shape=='travel_prague_after_dark':
        draw.rectangle((0,0,999,1499),fill=ink)
        photo(0,(0,0,1000,800));photo(1,(28,1090,972,1435))
        diamond(820);diamond(1070)
    elif shape=='travel_prague_christmas':
        draw.rectangle((0,0,999,1499),fill=ink)
        line(22);line(286)
        draw.rectangle((18,292,982,1440),outline=accent,width=5)
        photo(0,(24,298,976,1434))
    elif shape=='travel_prague_sunrise':
        photo(0,(28,28,972,660),frame=7,shadow=True)
        photo(1,(44,948,956,1450),frame=7,shadow=True)
        draw.rectangle((28,879,972,932),fill=ink)
        line(833,36,95);line(833,905,964)
    elif shape=='travel_prague_beyond':
        photo(0,(24,24,976,960),frame=6,shadow=True)
        photo(1,(430,984,976,1434),frame=6,shadow=True)
        line(988,38,394,color=ink);line(1424,38,394,color=ink)
    elif shape=='travel_prague_views':
        draw.rectangle((0,0,999,1499),fill=ink)
        photo(0,(0,0,1000,600));photo(1,(24,900,976,1434))
        line(604,0,999);line(889,70,930)
    elif shape=='travel_prague_explore':
        draw.rectangle((12,12,988,1494),outline=ink,width=3)
        photo(0,(28,28,972,664))
        photo(1,(28,942,490,1440));photo(2,(510,942,972,1440))
        line(767,65,935,color=ink);line(897,65,935,color=ink)
    elif shape=='travel_prague_bucket':
        draw.rectangle((0,0,999,1499),fill=ink)
        photo(0,(24,24,490,640));photo(1,(510,24,976,640))
        draw.rectangle((24,659,976,901),fill=paper)
        line(651,30,970);line(907,30,970)
        draw.polygon(((66,853),(934,853),(914,877),(934,896),(66,896),(86,877)),fill=accent)
        photo(2,(24,914,976,1440))
    elif shape=='travel_prague_first':
        draw.rectangle((18,18,982,1166),outline=accent,width=5)
        photo(0,(24,24,976,1160))
        draw.rectangle((18,1178,982,1450),outline=ink,width=2)
        line(1427,48,90);line(1427,910,952)
    elif shape=='travel_prague_fairytale':
        draw.rectangle((8,8,992,1496),outline=ink,width=4)
        draw.rectangle((16,16,984,1488),outline=ink,width=1)
        photo(0,(20,260,494,1450),arch=True)
        photo(1,(506,260,980,1450),arch=True)
        # Inner arch outlines retain the double-border language of the reference.
        mask_draw=ImageDraw.Draw(coverage)
        for left,right in ((20,494),(506,980)):
            draw.arc((left,260,right-1,733),180,360,fill=ink,width=3)
            draw.line((left,497,left,1449,right-1,1449,right-1,497),fill=ink,width=3)
            mask_draw.arc((left,260,right-1,733),180,360,fill=0,width=3)
            mask_draw.line((left,497,left,1449,right-1,1449,right-1,497),fill=0,width=3)
        line(249,110,890)
    elif shape=='travel_prague_guide':
        photo(0,(0,0,1000,670));photo(1,(28,932,972,1435))
        line(675,0,999,color=ink,width=4)
        line(712,62,288,color=ink);line(712,712,938,color=ink)
        draw.rectangle((48,884,952,927),fill=ink)
    else:raise ValueError('Choose a Prague editorial template')
    return base,coverage
