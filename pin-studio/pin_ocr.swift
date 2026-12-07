import Foundation
import Vision
import ImageIO
let path=CommandLine.arguments[1]
let request=VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = true
request.recognitionLanguages = ["en-US", "fr-FR"]
request.minimumTextHeight = 0.008
try VNImageRequestHandler(url:URL(fileURLWithPath:path)).perform([request])
let lines=(request.results ?? []).compactMap { observation -> [String:Any]? in
 guard let result=observation.topCandidates(1).first,result.confidence>=0.15 else {return nil}
 let box=observation.boundingBox
 return ["text":result.string,"confidence":result.confidence,"x":Double(box.minX),"y":Double(box.minY),"height":Double(box.height)]
}.sorted { ($0["y"] as! Double)>($1["y"] as! Double) }
let result=try JSONSerialization.data(withJSONObject:lines,options:[.sortedKeys])
print(String(data:result,encoding:.utf8)!)
