#include <vulkan/vulkan.h>
#include <stdio.h>
#include <string.h>
int main(void){
 VkInstance instance;
 VkApplicationInfo a={.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO,.apiVersion=VK_API_VERSION_1_2};
 VkInstanceCreateInfo c={.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,.pApplicationInfo=&a};
 if(vkCreateInstance(&c,0,&instance))return 1;
 VkPhysicalDevice d[64];uint32_t count=64;
 if(vkEnumeratePhysicalDevices(instance,&count,d))return 2;
 for(unsigned i=0;i<count;i++){
  VkPhysicalDeviceProperties p;
  vkGetPhysicalDeviceProperties(d[i],&p);
  VkExtensionProperties ext[1024];uint32_t size=1024;int ok=0;
  if(!vkEnumerateDeviceExtensionProperties(d[i],0,&size,ext))
   for(unsigned j=0;j<size;j++)if(!strcmp(ext[j].extensionName,VK_EXT_MEMORY_BUDGET_EXTENSION_NAME))ok=1;
  VkPhysicalDeviceMemoryBudgetPropertiesEXT b={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MEMORY_BUDGET_PROPERTIES_EXT};
  VkPhysicalDeviceMemoryProperties2 m={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MEMORY_PROPERTIES_2,.pNext=ok?&b:NULL};
  vkGetPhysicalDeviceMemoryProperties2(d[i],&m);
  unsigned long long total=0,freebytes=0;
  for(unsigned j=0;j<m.memoryProperties.memoryHeapCount;j++){
   VkMemoryHeap heap=m.memoryProperties.memoryHeaps[j];
   if((heap.flags&VK_MEMORY_HEAP_DEVICE_LOCAL_BIT)&&heap.size>total){
    total=heap.size; freebytes=b.heapBudget[j]>b.heapUsage[j]?b.heapBudget[j]-b.heapUsage[j]:0;
   }
  }
  printf("%llu\t%lld\t%s\n",total,ok?(long long)freebytes:-1LL,p.deviceName);
 }
 vkDestroyInstance(instance,0);
}
