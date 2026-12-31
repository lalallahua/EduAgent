/** Seek, rate changes, buffering and pause are all reflected by the media clock. */
export function progressAt(seconds:number,duration:number){
  return Number.isFinite(duration)&&duration>0?Math.max(0,Math.min(seconds/duration,1)):0;
}
export function cueAt(progress:number,count:number){
  return Math.min(count-1,Math.floor(progress*count));
}
